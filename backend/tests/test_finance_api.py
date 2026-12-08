from conftest import auth, bootstrap


def test_dashboard_summary_and_anomalies(client):
    token, _ = bootstrap(client)
    headers = auth(token)
    response = client.get("/api/dashboard", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["summary"]["records"] == 16
    assert body["summary"]["budget"] == 876000.0
    assert body["summary"]["actual"] == 922500.0
    assert len(body["variance"]) == 4
    assert isinstance(body["anomalies"], list)


def test_admin_import_replaces_org_dataset(client):
    token, _ = bootstrap(client)
    csv_data = b"department,category,period,budget,actual\nOps,Travel,Q1,100,120\n"
    response = client.post("/api/financials/import", headers=auth(token), files={"file": ("finance.csv", csv_data, "text/csv")})
    assert response.status_code == 200, response.text
    assert response.json()["records"] == 1
    summary = client.get("/api/financials/summary", headers=auth(token)).json()
    assert summary["budget"] == 100.0
    assert summary["actual"] == 120.0


def test_standard_user_cannot_import(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "limited@example.com", "full_name": "Limited User",
        "password": "Limited-User-Password-123!", "role": "user", "plan": "premium",
    }).json()
    token = client.post("/api/auth/login", json={"email": "limited@example.com", "password": "Limited-User-Password-123!"}).json()["access_token"]
    response = client.post("/api/financials/import", headers=auth(token), files={"file": ("finance.csv", b"department,category,period,budget,actual\nOps,Travel,Q1,10,11\n", "text/csv")})
    assert response.status_code == 403


def test_import_rejects_missing_columns_and_negative_values(client):
    token, _ = bootstrap(client)
    missing = client.post("/api/financials/import", headers=auth(token), files={"file": ("bad.csv", b"department,actual\nOps,10\n", "text/csv")})
    assert missing.status_code == 422
    negative = client.post("/api/financials/import", headers=auth(token), files={"file": ("bad.csv", b"department,category,period,budget,actual\nOps,Travel,Q1,-1,10\n", "text/csv")})
    assert negative.status_code == 422


def test_forecast_scenario_and_report(client):
    token, _ = bootstrap(client)
    headers = auth(token)
    forecast = client.get("/api/forecast?periods=2", headers=headers)
    assert forecast.status_code == 200
    assert len(forecast.json()["forecast"]) == 2
    assert forecast.json()["forecast"][0]["upper_bound"] >= forecast.json()["forecast"][0]["value"]
    scenario = client.post("/api/scenario", headers=headers, json={"cost_change_pct": 10, "revenue": 1000})
    assert scenario.status_code == 200
    assert scenario.json()["adjusted_cost"] == 1014750.0
    report = client.get("/api/reports/excel", headers=headers)
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")


def test_scenario_rejects_invalid_range(client):
    token, _ = bootstrap(client)
    response = client.post("/api/scenario", headers=auth(token), json={"cost_change_pct": 900})
    assert response.status_code == 422


def test_ml_studio_trains_backtests_and_persists_run(client):
    token, _ = bootstrap(client)
    trained = client.post("/api/ml/forecast/run?metric=actual&periods=3", headers=auth(token))
    assert trained.status_code == 200, trained.text
    result = trained.json()
    assert result["run_id"] > 0
    assert result["algorithm"] in {"linear_trend", "naive_last_value"}
    assert result["training_points"] == 3
    assert result["validation_points"] == 1
    assert result["evaluation"]["mae"] >= 0
    assert result["evaluation"]["rmse"] >= 0
    assert len(result["forecast"]) == 3
    assert result["features"]["split"] == "chronological; latest observations held out"
    listed = client.get("/api/ml/runs", headers=auth(token))
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == result["run_id"]
    assert len(listed.json()[0]["training_history"]) == 4
    assert len(listed.json()[0]["forecast"]) == 3


def test_ml_studio_is_premium_only(client):
    admin_token, _ = bootstrap(client)
    client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "ml-standard@example.com", "full_name": "ML Standard",
        "password": "ML-Standard-Password-123!", "role": "user", "plan": "standard",
    })
    token = client.post("/api/auth/login", json={
        "email": "ml-standard@example.com", "password": "ML-Standard-Password-123!",
    }).json()["access_token"]
    assert client.post("/api/ml/forecast/run", headers=auth(token)).status_code == 402
    assert client.get("/api/ml/anomalies", headers=auth(token)).status_code == 402


def test_ml_forecast_requires_three_distinct_periods(client):
    token, _ = bootstrap(client)
    csv_data = b"department,category,period,budget,actual\nOps,Travel,Q1,100,110\nOps,Travel,Q2,120,130\n"
    assert client.post("/api/financials/import", headers=auth(token), files={"file": ("two-periods.csv", csv_data, "text/csv")}).status_code == 200
    response = client.post("/api/ml/forecast/run", headers=auth(token))
    assert response.status_code == 422


def test_financial_records_are_workspace_scoped(client):
    from app.database import SessionLocal
    from app.models import FinancialRecord, Organization

    token, _ = bootstrap(client)
    with SessionLocal() as db:
        other = Organization(name="Isolated Workspace", slug="isolated-workspace")
        db.add(other)
        db.flush()
        db.add(FinancialRecord(
            organization_id=other.id, department="Secret", category="Sensitive",
            period="P1", budget=999999, actual=1, currency="INR",
        ))
        db.commit()
    response = client.get("/api/financials/summary", headers=auth(token))
    assert response.status_code == 200
    assert response.json()["records"] == 16
    assert response.json()["budget"] == 876000.0
