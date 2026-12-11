from io import BytesIO

import pandas as pd

from conftest import auth, bootstrap, verified_login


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


def test_workspace_user_can_replace_shared_dataset(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "limited@example.com", "full_name": "Limited User",
        "password": "Limited-User-Password-123!", "role": "user",
    }).json()
    token, _ = verified_login(client, "limited@example.com", "Limited-User-Password-123!")
    response = client.post("/api/financials/import", headers=auth(token), files={"file": ("finance.csv", b"department,category,period,budget,actual\nOps,Travel,Q1,10,11\n", "text/csv")})
    assert response.status_code == 200
    assert response.json()["records"] == 1
    assert response.json()["summary"]["budget"] == 10


def test_import_rejects_missing_columns_and_negative_values(client):
    token, _ = bootstrap(client)
    missing = client.post("/api/financials/import", headers=auth(token), files={"file": ("bad.csv", b"department,actual\nOps,10\n", "text/csv")})
    assert missing.status_code == 422
    negative = client.post("/api/financials/import", headers=auth(token), files={"file": ("bad.csv", b"department,category,period,budget,actual\nOps,Travel,Q1,-1,10\n", "text/csv")})
    assert negative.status_code == 422
    negative_revenue = client.post("/api/financials/import", headers=auth(token), files={"file": ("bad.csv", b"department,category,period,budget,actual,revenue\nOps,Travel,Q1,1,1,-1\n", "text/csv")})
    assert negative_revenue.status_code == 422


def test_import_accepts_xlsx_and_enforces_empty_and_size_limits(client):
    from app.main import MAX_UPLOAD_MB

    token, _ = bootstrap(client)
    workbook = BytesIO()
    pd.DataFrame([{
        "department": "Operations", "category": "Cloud",
        "period": "2025-Q1", "budget": 100, "actual": 125,
    }]).to_excel(workbook, index=False)
    imported = client.post(
        "/api/financials/import",
        headers=auth(token),
        files={"file": ("finance.xlsx", workbook.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imported.status_code == 200
    assert imported.json()["records"] == 1
    assert imported.json()["summary"]["budget"] == 100
    assert imported.json()["summary"]["actual"] == 125

    empty = client.post(
        "/api/financials/import",
        headers=auth(token),
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty.status_code == 400

    oversized = client.post(
        "/api/financials/import",
        headers=auth(token),
        files={"file": ("oversized.csv", b"x" * (MAX_UPLOAD_MB * 1024 * 1024 + 1), "text/csv")},
    )
    assert oversized.status_code == 413


def test_financial_forecast_and_backtest_sort_imported_periods(client):
    token, _ = bootstrap(client)
    csv_data = (
        b"department,category,period,budget,actual\n"
        b"Ops,Cloud,2025-Q2,120,120\n"
        b"Ops,Cloud,2024-Q4,100,100\n"
        b"Ops,Cloud,2025-Q3,130,130\n"
        b"Ops,Cloud,2025-Q1,110,110\n"
    )
    imported = client.post(
        "/api/financials/import",
        headers=auth(token),
        files={"file": ("out-of-order.csv", csv_data, "text/csv")},
    )
    assert imported.status_code == 200

    forecast = client.get("/api/forecast?periods=2", headers=auth(token)).json()
    assert [item["period"] for item in forecast["history"]] == [
        "2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3",
    ]
    assert [item["value"] for item in forecast["forecast"]] == [140.0, 150.0]

    backtest = client.post("/api/ml/forecast/run?periods=2", headers=auth(token)).json()
    assert backtest["evaluation"]["validation_periods"] == ["2025-Q3"]
    assert backtest["evaluation"]["mae"] == 0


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
    from openpyxl import load_workbook
    workbook = load_workbook(BytesIO(report.content), data_only=True)
    assert workbook.sheetnames == ["Executive Summary", "Department Variance", "Source Data"]
    summary_sheet = workbook["Executive Summary"]
    summary_values = dict(zip(
        (cell.value for cell in summary_sheet[1]),
        (cell.value for cell in summary_sheet[2]),
    ))
    assert summary_values["budget"] == 876000.0
    assert summary_values["actual"] == 922500.0
    assert summary_values["variance"] == 46500.0
    assert workbook["Source Data"].max_row == 17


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


def test_ml_studio_is_available_to_workspace_users(client):
    admin_token, _ = bootstrap(client)
    client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "ml-standard@example.com", "full_name": "ML Standard",
        "password": "ML-Standard-Password-123!", "role": "user",
    })
    token, _ = verified_login(client, "ml-standard@example.com", "ML-Standard-Password-123!")
    trained = client.post("/api/ml/forecast/run?metric=actual&periods=3", headers=auth(token))
    assert trained.status_code == 200, trained.text
    assert client.get("/api/ml/anomalies", headers=auth(token)).status_code == 200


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
