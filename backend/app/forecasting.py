"""Small, explainable statistical models. No model weights or GPU downloads required."""
from __future__ import annotations

import numpy as np
import pandas as pd
from .ml.financial_transformer import sort_period_frame


def aggregate_periods(df: pd.DataFrame, metric: str) -> pd.DataFrame:
    """Aggregate a financial metric and return periods in chronological order."""
    grouped = df.groupby("period", sort=False)[metric].sum(min_count=1).dropna().reset_index()
    return sort_period_frame(grouped, "period")


def forecast_series(df: pd.DataFrame, periods: int = 4, metric: str = "actual") -> list[dict]:
    if metric not in {"actual", "budget", "revenue"}:
        raise ValueError("metric must be actual, budget or revenue")
    if metric not in df.columns or (metric == "revenue" and df[metric].isna().all()):
        raise ValueError(f"Dataset does not contain usable {metric} values")
    if periods < 1 or periods > 24:
        raise ValueError("periods must be between 1 and 24")
    grouped = aggregate_periods(df, metric)
    values = grouped[metric].astype(float).to_numpy()
    if len(values) == 0:
        return []
    x = np.arange(len(values), dtype=float)
    if len(values) > 1:
        slope, intercept = np.polyfit(x, values, 1)
        residuals = values - (intercept + slope * x)
        residual_std = float(np.std(residuals, ddof=1)) if len(values) > 2 else abs(float(residuals[-1]))
    else:
        slope, intercept, residual_std = 0.0, float(values[0]), 0.0
    future_x = len(values) + np.arange(periods)
    forecast_values = np.maximum(0.0, intercept + slope * future_x)
    output = []
    for index, value in enumerate(forecast_values):
        horizon = index + 1
        band = 1.96 * residual_std * np.sqrt(1 + horizon / max(1, len(values)))
        output.append({
            "period": f"Forecast {horizon}", "value": round(float(value), 2), "kind": "forecast",
            "lower_bound": round(max(0.0, float(value - band)), 2),
            "upper_bound": round(float(value + band), 2),
        })
    return output


def scenario_analysis(df: pd.DataFrame, cost_change_pct: float = 0.0, revenue: float = 0.0, revenue_change_pct: float = 0.0) -> dict:
    if not -100 <= cost_change_pct <= 500 or not -100 <= revenue_change_pct <= 500:
        raise ValueError("Scenario percentage changes must be between -100 and 500")
    if revenue < 0 or not np.isfinite([cost_change_pct, revenue, revenue_change_pct]).all():
        raise ValueError("Scenario inputs must be finite and revenue cannot be negative")
    base_cost = float(df.actual.sum()) if not df.empty else 0.0
    adjusted_cost = base_cost * (1 + cost_change_pct / 100)
    adjusted_revenue = revenue * (1 + revenue_change_pct / 100)
    return {"base_cost": round(base_cost, 2), "adjusted_cost": round(adjusted_cost, 2), "cost_delta": round(adjusted_cost-base_cost, 2), "base_revenue": round(revenue, 2), "adjusted_revenue": round(adjusted_revenue, 2), "net_after_scenario": round(adjusted_revenue-adjusted_cost, 2)}


def _regression_predictions(train_values: np.ndarray, target_indices: np.ndarray) -> np.ndarray:
    """Fit a one-feature linear model (time index) using NumPy least squares."""
    train_x = np.arange(len(train_values), dtype=float)
    design = np.column_stack([np.ones(len(train_x)), train_x])
    coefficients, *_ = np.linalg.lstsq(design, train_values.astype(float), rcond=None)
    target_design = np.column_stack([np.ones(len(target_indices)), target_indices.astype(float)])
    return target_design @ coefficients


def _regression_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    errors = actual.astype(float) - predicted.astype(float)
    absolute = np.abs(errors)
    mae = float(np.mean(absolute)) if len(errors) else 0.0
    rmse = float(np.sqrt(np.mean(errors ** 2))) if len(errors) else 0.0
    nonzero = np.abs(actual) > 1e-9
    mape = float(np.mean(absolute[nonzero] / np.abs(actual[nonzero])) * 100) if nonzero.any() else None
    denominator = float(np.sum((actual - np.mean(actual)) ** 2)) if len(actual) else 0.0
    r2 = 1.0 - float(np.sum(errors ** 2)) / denominator if len(actual) > 1 and denominator > 1e-12 else None
    return {
        "mae": round(mae, 4), "rmse": round(rmse, 4),
        "mape_pct": round(mape, 4) if mape is not None else None,
        "r2": round(r2, 4) if r2 is not None else None,
    }


def train_forecast_model(df: pd.DataFrame, periods: int = 4, metric: str = "actual") -> dict:
    """Train and chronologically backtest a compact trend model against a naïve baseline.

    No model weights are downloaded. Inputs are period aggregates in chronological order,
    the validation window is always the latest observations, and the selected method is
    refit on all available observations before forecast generation.
    """
    if metric not in {"actual", "budget", "revenue"}:
        raise ValueError("metric must be actual, budget or revenue")
    if periods < 1 or periods > 24:
        raise ValueError("periods must be between 1 and 24")
    if metric not in df.columns:
        raise ValueError(f"Dataset does not contain {metric} values")
    grouped = aggregate_periods(df, metric)
    values = grouped[metric].astype(float).to_numpy()
    labels = grouped["period"].astype(str).tolist()
    if len(values) < 3:
        raise ValueError("At least three distinct periods are required for ML training and holdout evaluation.")
    if not np.isfinite(values).all():
        raise ValueError("Training data contains non-finite values.")

    validation_count = max(1, min(3, int(np.ceil(len(values) * 0.25))))
    train_values = values[:-validation_count]
    validation_values = values[-validation_count:]
    validation_indices = np.arange(len(train_values), len(values), dtype=float)
    trend_validation = np.maximum(0.0, _regression_predictions(train_values, validation_indices))
    naive_validation = np.repeat(max(0.0, float(train_values[-1])), validation_count)
    trend_metrics = _regression_metrics(validation_values, trend_validation)
    naive_metrics = _regression_metrics(validation_values, naive_validation)
    algorithm = "linear_trend" if trend_metrics["mae"] <= naive_metrics["mae"] else "naive_last_value"

    if algorithm == "linear_trend":
        fitted_indices = np.arange(len(values), dtype=float)
        fitted = _regression_predictions(values, fitted_indices)
        future_indices = len(values) + np.arange(periods, dtype=float)
        future_values = np.maximum(0.0, _regression_predictions(values, future_indices))
    else:
        fitted = np.r_[values[0], values[:-1]]
        future_values = np.repeat(max(0.0, float(values[-1])), periods)

    residuals = values - fitted
    residual_std = float(np.std(residuals, ddof=1)) if len(residuals) > 2 else float(np.std(residuals))
    forecast = []
    for index, value in enumerate(future_values):
        horizon = index + 1
        uncertainty = 1.96 * residual_std * np.sqrt(1 + horizon / len(values))
        forecast.append({
            "period": f"Forecast {horizon}", "value": round(float(value), 2),
            "kind": "forecast", "lower_bound": round(max(0.0, float(value - uncertainty)), 2),
            "upper_bound": round(max(0.0, float(value + uncertainty)), 2),
        })

    selected_validation = trend_metrics if algorithm == "linear_trend" else naive_metrics
    evaluation = {
        **selected_validation,
        "baseline_mae": naive_metrics["mae"],
        "linear_trend_mae": trend_metrics["mae"],
        "selected_model_mae": selected_validation["mae"],
        "validation_strategy": "chronological_holdout",
        "validation_periods": labels[-validation_count:],
        "residual_std_full_fit": round(residual_std, 4),
    }
    return {
        "metric": metric,
        "algorithm": algorithm,
        "training_points": len(train_values),
        "validation_points": len(validation_values),
        "history": [{"period": label, "value": round(float(value), 2)} for label, value in zip(labels, values)],
        "forecast": forecast,
        "evaluation": evaluation,
        "features": {
            "features": ["period_index"],
            "target": metric,
            "aggregation": "sum by period, ordered chronologically",
            "split": "chronological; latest observations held out",
            "candidate_models": ["linear_trend", "naive_last_value"],
            "selection_rule": "choose lower holdout MAE; ties select linear_trend",
            "model_artifact": "not persisted; model is reproducible from stored financial records and metadata",
        },
        "warning": "Forecasts are indicative planning estimates, not guarantees or investment recommendations. Holdout metrics are based on a small historical sample.",
    }
