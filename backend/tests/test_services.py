import pandas as pd
import pytest
from app.finance import normalize_financials, summary, variance_table, deterministic_answer, detect_ml_anomalies
from app.forecasting import forecast_series, scenario_analysis, train_forecast_model
from app.documents import split_chunks, search_documents


def frame():
    return pd.DataFrame([
        {"department": "Marketing", "category": "Ads", "period": "Q1", "budget": 100, "actual": 120},
        {"department": "Engineering", "category": "Cloud", "period": "Q1", "budget": 200, "actual": 180},
        {"department": "Marketing", "category": "Ads", "period": "Q2", "budget": 100, "actual": 130},
    ])


def test_finance_summary_and_variance():
    data = frame()
    result = summary(data)
    assert result["budget"] == 400
    assert result["actual"] == 430
    marketing = next(row for row in variance_table(data) if row["department"] == "Marketing")
    assert marketing["variance"] == 50
    answer, analysis = deterministic_answer("Which department has largest variance?", data)
    assert "Marketing" in answer
    assert analysis["summary"]["records"] == 3


def test_normalization_rejects_bad_data():
    with pytest.raises(ValueError, match="Missing required"):
        normalize_financials(pd.DataFrame([{"department": "Ops"}]))
    bad = frame()
    bad.loc[0, "budget"] = -5
    with pytest.raises(ValueError, match="negative"):
        normalize_financials(bad)


def test_forecast_and_scenario_are_bounded():
    predictions = forecast_series(frame(), periods=3)
    assert len(predictions) == 3
    assert all(point["upper_bound"] >= point["value"] >= point["lower_bound"] for point in predictions)
    with pytest.raises(ValueError):
        forecast_series(frame(), periods=25)
    result = scenario_analysis(frame(), 10, 500, 20)
    assert result["adjusted_cost"] == 473
    assert result["adjusted_revenue"] == 600


def test_document_chunking_handles_empty_and_long_text():
    assert split_chunks("  ") == []
    chunks = split_chunks("policy " * 1000)
    assert len(chunks) > 1
    assert all(chunks)


def test_ml_training_backtests_against_naive_baseline():
    data = pd.DataFrame([
        {"department": "Ops", "category": "Cloud", "period": f"P{i}", "budget": 100 + i * 10, "actual": 110 + i * 10}
        for i in range(6)
    ])
    result = train_forecast_model(data, periods=2, metric="actual")
    assert result["algorithm"] in {"linear_trend", "naive_last_value"}
    assert result["training_points"] == 4
    assert result["validation_points"] == 2
    assert result["evaluation"]["mae"] == 0
    assert result["forecast"][0]["value"] >= 0
    assert result["features"]["features"] == ["period_index"]


def test_ml_training_rejects_too_little_history():
    data = pd.DataFrame([
        {"department": "Ops", "category": "Cloud", "period": "P1", "budget": 100, "actual": 110},
        {"department": "Ops", "category": "Cloud", "period": "P2", "budget": 110, "actual": 120},
    ])
    with pytest.raises(ValueError, match="three distinct periods"):
        train_forecast_model(data)


def test_robust_mad_anomaly_detection_flags_outlier():
    data = pd.DataFrame([
        {"department": f"Department {index}", "category": "Travel", "period": "Q1", "budget": 100, "actual": 100 + variance}
        for index, variance in enumerate([0, 1, 2, 2, 50])
    ])
    result = detect_ml_anomalies(data)
    assert result["detector"] == "robust_mad"
    assert result["sample_size"] == 5
    assert len(result["anomalies"]) == 1
    assert result["anomalies"][0]["department"] == "Department 4"


def test_import_rejects_mixed_reporting_currencies():
    data = frame()
    data["currency"] = ["INR", "USD", "INR"]
    with pytest.raises(ValueError, match="one reporting currency"):
        normalize_financials(data)


def test_import_rejects_negative_revenue():
    data = frame()
    data["revenue"] = [100, -1, 200]
    with pytest.raises(ValueError, match="revenue.*negative"):
        normalize_financials(data)


def test_forecasts_and_backtests_order_periods_chronologically():
    unsorted = pd.DataFrame([
        {"period": "2025-Q2", "actual": 120},
        {"period": "2024-Q4", "actual": 100},
        {"period": "2025-Q3", "actual": 130},
        {"period": "2025-Q1", "actual": 110},
    ])
    ordered = unsorted.iloc[[1, 3, 0, 2]].reset_index(drop=True)

    assert forecast_series(unsorted, periods=2) == forecast_series(ordered, periods=2)
    result = train_forecast_model(unsorted, periods=2)
    assert [row["period"] for row in result["history"]] == [
        "2024-Q4", "2025-Q1", "2025-Q2", "2025-Q3",
    ]
    assert result["evaluation"]["validation_periods"] == ["2025-Q3"]
    assert [point["value"] for point in result["forecast"]] == [140.0, 150.0]


def test_excel_report_escapes_formula_injection_strings():
    from app.reports import _safe_for_excel

    unsafe = pd.DataFrame({"department": ["=1+1", "  =1+1", "\t=1+1", "+SUM(A1:A2)", "normal"]})
    safe = _safe_for_excel(unsafe)
    assert safe["department"].tolist() == ["'=1+1", "'  =1+1", "'\t=1+1", "'+SUM(A1:A2)", "normal"]
