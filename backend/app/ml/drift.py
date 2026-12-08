from __future__ import annotations

import math

import numpy as np
import pandas as pd


def population_stability_index(reference, current, bins: int = 10) -> float:
    """Compute PSI with reference quantile bins and epsilon-smoothed proportions."""
    ref = np.asarray(reference, dtype=float)
    cur = np.asarray(current, dtype=float)
    ref = ref[np.isfinite(ref)]
    cur = cur[np.isfinite(cur)]
    if len(ref) < 2 or len(cur) < 2:
        return 0.0
    quantiles = np.linspace(0, 1, max(3, min(int(bins), 10)) + 1)
    edges = np.unique(np.quantile(ref, quantiles))
    if len(edges) < 2:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    ref_counts = np.histogram(ref, bins=edges)[0].astype(float)
    cur_counts = np.histogram(cur, bins=edges)[0].astype(float)
    ref_pct = np.maximum(ref_counts / max(1, ref_counts.sum()), 1e-6)
    cur_pct = np.maximum(cur_counts / max(1, cur_counts.sum()), 1e-6)
    return float(np.sum((cur_pct - ref_pct) * np.log(cur_pct / ref_pct)))


def _evidently_summary(reference: pd.DataFrame, current: pd.DataFrame) -> dict | None:
    try:
        from evidently import Report
        from evidently.presets import DataDriftPreset
        report = Report(metrics=[DataDriftPreset()])
        snapshot = report.run(reference_data=reference, current_data=current)
        payload = snapshot.dict() if hasattr(snapshot, "dict") else {}
        return {"available": True, "report_generated": True, "metrics": payload}
    except Exception as exc:
        return {"available": True, "report_generated": False, "reason": str(exc)[:240]}


def detect_drift(frame: pd.DataFrame, reference_fraction: float = 0.7, threshold: float = 0.2) -> dict:
    if not 0.5 <= reference_fraction < 1:
        raise ValueError("reference_fraction must be between 0.5 and 1")
    if not 0 < threshold <= 5:
        raise ValueError("threshold must be between 0 and 5")
    required = {"period"}
    if frame.empty or not required.issubset(frame.columns):
        return {
            "status": "insufficient_data", "reference_rows": 0, "current_rows": 0,
            "reference_periods": [], "current_periods": [], "threshold": threshold,
            "method": "population_stability_index", "features": [],
            "evidently": {"available": False, "report_generated": False},
            "note": "A reporting period column and at least six distinct periods are required.",
        }

    # Compare time windows, not arbitrary row slices: several departments may
    # contribute records to each period, so aggregate financial measures first.
    selected = [name for name in ("budget", "actual", "revenue") if name in frame.columns]
    if not selected:
        return {
            "status": "insufficient_data", "reference_rows": 0, "current_rows": 0,
            "reference_periods": [], "current_periods": [], "threshold": threshold,
            "method": "population_stability_index", "features": [],
            "evidently": {"available": False, "report_generated": False},
            "note": "No numeric financial fields are available for drift monitoring.",
        }
    aggregated = frame.groupby("period", sort=False)[selected].sum(min_count=1).reset_index()
    from .financial_transformer import sort_period_frame
    aggregated = sort_period_frame(aggregated, "period")
    numeric = [
        name for name in selected
        if pd.to_numeric(aggregated[name], errors="coerce").notna().sum() >= 4
    ]
    if len(aggregated) < 6 or not numeric:
        return {
            "status": "insufficient_data", "reference_rows": 0, "current_rows": 0,
            "reference_periods": [], "current_periods": [], "threshold": threshold,
            "method": "population_stability_index", "features": [],
            "evidently": {"available": False, "report_generated": False},
            "note": "At least six distinct reporting periods and one numeric financial feature are required.",
        }

    split = max(2, min(len(aggregated) - 2, int(len(aggregated) * reference_fraction)))
    reference = aggregated.iloc[:split].copy()
    current = aggregated.iloc[split:].copy()
    results = []
    for feature in numeric:
        left = pd.to_numeric(reference[feature], errors="coerce").dropna().to_numpy(dtype=float)
        right = pd.to_numeric(current[feature], errors="coerce").dropna().to_numpy(dtype=float)
        psi = population_stability_index(left, right)
        results.append({
            "feature": feature, "psi": round(psi, 6), "drift_detected": psi >= threshold,
            "reference_mean": round(float(np.mean(left)), 4) if len(left) else None,
            "current_mean": round(float(np.mean(right)), 4) if len(right) else None,
        })
    evidently = None
    try:
        import importlib.util
        if importlib.util.find_spec("evidently") is not None:
            evidently = _evidently_summary(
                reference[numeric].replace([np.inf, -np.inf], np.nan).dropna(),
                current[numeric].replace([np.inf, -np.inf], np.nan).dropna(),
            )
    except (ImportError, ValueError):
        evidently = None
    return {
        "status": "drift_detected" if any(item["drift_detected"] for item in results) else "stable",
        "reference_rows": len(reference), "current_rows": len(current),
        "reference_periods": reference["period"].astype(str).tolist(),
        "current_periods": current["period"].astype(str).tolist(),
        "threshold": threshold, "method": "population_stability_index",
        "features": results,
        "evidently": evidently or {"available": False, "report_generated": False},
        "note": "Drift is calculated across chronological period aggregates. Flags indicate a distribution change; inspect data quality and model performance before retraining.",
    }
