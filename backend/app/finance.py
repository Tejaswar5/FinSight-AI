from __future__ import annotations

from io import BytesIO
import re
import numpy as np
import pandas as pd
from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from .models import FinancialRecord

REQUIRED_COLUMNS = {"department", "category", "period", "budget", "actual"}


def normalize_financials(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        raise ValueError("Financial dataset contains no records.")
    frame = df.copy()
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}.")
    for column in ("budget", "actual"):
        raw = frame[column]
        parsed = pd.to_numeric(raw, errors="coerce")
        if (raw.notna() & parsed.isna()).any() or not np.isfinite(parsed.dropna().to_numpy(dtype=float)).all():
            raise ValueError(f"Column '{column}' contains invalid numeric values.")
        if (parsed.dropna() < 0).any():
            raise ValueError(f"Column '{column}' cannot contain negative values.")
        frame[column] = parsed.fillna(0.0).astype(float)
    if "revenue" in frame.columns:
        raw = frame["revenue"]
        parsed = pd.to_numeric(raw, errors="coerce")
        if (raw.notna() & parsed.isna()).any() or not np.isfinite(parsed.dropna().to_numpy(dtype=float)).all():
            raise ValueError("Column 'revenue' contains invalid numeric values.")
        if (parsed.dropna() < 0).any():
            raise ValueError("Column 'revenue' cannot contain negative values.")
        frame["revenue"] = parsed.fillna(0.0).astype(float)
    for column in ("department", "category", "period"):
        frame[column] = frame[column].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
        if frame[column].str.len().gt(160 if column != "period" else 80).any():
            raise ValueError(f"Column '{column}' contains values that are too long.")
    if "currency" not in frame.columns:
        frame["currency"] = "INR"
    frame["currency"] = frame["currency"].fillna("INR").astype(str).str.strip().str.upper()
    if not frame["currency"].str.fullmatch(r"[A-Z]{3}").all():
        raise ValueError("Currency values must be three-letter currency codes, such as INR or USD.")
    if frame["currency"].nunique() > 1:
        raise ValueError("A workspace dataset must use one reporting currency. Convert amounts before importing mixed currencies.")
    if len(frame) > 100_000:
        raise ValueError("A single import is limited to 100,000 rows.")
    return frame


def parse_financial_upload(filename: str, content: bytes) -> pd.DataFrame:
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix == "csv":
        frame = pd.read_csv(BytesIO(content))
    elif suffix == "xlsx":
        frame = pd.read_excel(BytesIO(content), engine="openpyxl")
    else:
        raise ValueError("Financial imports must be CSV or XLSX files.")
    return normalize_financials(frame)


def records_dataframe(db: Session, organization_id: int) -> pd.DataFrame:
    rows = db.scalars(select(FinancialRecord).where(FinancialRecord.organization_id == organization_id).order_by(FinancialRecord.id)).all()
    return pd.DataFrame([{
        "department": row.department, "category": row.category, "period": row.period,
        "budget": row.budget, "actual": row.actual, "revenue": row.revenue,
        "currency": row.currency,
    } for row in rows], columns=["department", "category", "period", "budget", "actual", "revenue", "currency"])


def replace_financial_records(db: Session, organization_id: int, frame: pd.DataFrame) -> int:
    frame = normalize_financials(frame)
    db.execute(delete(FinancialRecord).where(FinancialRecord.organization_id == organization_id))
    records = []
    for row in frame.to_dict(orient="records"):
        records.append(FinancialRecord(
            organization_id=organization_id,
            department=str(row["department"]), category=str(row["category"]), period=str(row["period"]),
            budget=float(row["budget"]), actual=float(row["actual"]),
            revenue=float(row["revenue"]) if pd.notna(row.get("revenue")) else None,
            currency=str(row.get("currency", "INR"))[:3],
        ))
    db.add_all(records)
    return len(records)


def variance_table(df: pd.DataFrame) -> list[dict]:
    if df.empty:
        return []
    grouped = df.groupby("department", dropna=False)[["budget", "actual"]].sum().reset_index()
    grouped["variance"] = grouped["actual"] - grouped["budget"]
    grouped["variance_pct"] = grouped.apply(lambda row: (row["variance"] / row["budget"] * 100) if row["budget"] else None, axis=1)
    grouped["status"] = grouped["variance"].apply(lambda value: "unfavorable" if value > 0 else ("favorable" if value < 0 else "on-budget"))
    return grouped.round(2).to_dict(orient="records")


def summary(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"budget": 0.0, "actual": 0.0, "variance": 0.0, "variance_pct": None, "departments": 0, "records": 0, "status": "no-data", "currency": "INR"}
    budget, actual = float(df["budget"].sum()), float(df["actual"].sum())
    variance = actual - budget
    currencies = sorted(set(df.get("currency", pd.Series(["INR"])).fillna("INR").astype(str)))
    return {
        "budget": round(budget, 2), "actual": round(actual, 2), "variance": round(variance, 2),
        "variance_pct": round(variance / budget * 100, 2) if budget else None,
        "departments": int(df["department"].nunique()), "records": int(len(df)),
        "status": "unfavorable" if variance > 0 else ("favorable" if variance < 0 else "on-budget"),
        "currency": currencies[0] if len(currencies) == 1 else "MIXED",
    }


def detect_anomalies(df: pd.DataFrame) -> list[dict]:
    if df.empty:
        return []
    grouped = df.groupby(["department", "category"], as_index=False).agg(actual=("actual", "sum"), budget=("budget", "sum"))
    grouped["variance"] = grouped["actual"] - grouped["budget"]
    grouped["variance_pct"] = np.where(grouped["budget"] != 0, grouped["variance"] / grouped["budget"] * 100, np.nan)
    rows = grouped[(grouped["variance_pct"] > 10) | ((grouped["budget"] == 0) & (grouped["actual"] > 0))].copy()
    rows["severity"] = np.where(rows["variance_pct"].fillna(100) >= 30, "high", "medium")
    return rows.round(2).replace({np.nan: None}).to_dict(orient="records")


def deterministic_answer(question: str, df: pd.DataFrame) -> tuple[str, dict]:
    q, totals, departments = question.lower(), summary(df), variance_table(df)
    analysis = {"summary": totals, "department_variance": departments, "anomalies": detect_anomalies(df)}
    if not len(df):
        return "No financial records are available yet. Ask an administrator to import a CSV or XLSX dataset.", analysis
    if any(word in q for word in ("department", "highest", "largest", "variance", "over budget", "overspend")):
        unfavorable = [row for row in departments if row["variance"] > 0]
        if unfavorable:
            top = max(unfavorable, key=lambda row: row["variance"])
            percent = f" ({top['variance_pct']:.1f}%)" if top["variance_pct"] is not None else ""
            return f"{top['department']} has the largest unfavorable variance at {top['variance']:,.2f}{percent}. Review its category-level drivers and recent commitments.", analysis
        return "No department is currently above its aggregated budget. Continue monitoring commitments and timing differences.", analysis
    return (f"Across {totals['records']} records, budget is {totals['budget']:,.2f} and actual expenditure is {totals['actual']:,.2f}. "
            f"The net variance is {totals['variance']:,.2f} ({totals['status']}). There are {len(analysis['anomalies'])} flagged department/category exceptions."), analysis


def detect_ml_anomalies(df: pd.DataFrame) -> dict:
    """Robust-MAD outlier detection over department/category budget variance rates."""
    if df.empty:
        return {"detector": "robust_mad", "sample_size": 0, "anomalies": [], "note": "No financial records are available."}
    grouped = df.groupby(["department", "category"], as_index=False).agg(
        actual=("actual", "sum"), budget=("budget", "sum")
    )
    grouped["variance"] = grouped["actual"] - grouped["budget"]
    grouped["variance_pct"] = np.where(
        grouped["budget"] > 0, grouped["variance"] / grouped["budget"] * 100, np.nan
    )
    valid = grouped["variance_pct"].replace([np.inf, -np.inf], np.nan).dropna()
    if len(valid) < 4:
        return {
            "detector": "robust_mad",
            "sample_size": int(len(valid)),
            "anomalies": [],
            "note": "At least four non-zero-budget department/category aggregates are required for robust outlier scoring.",
        }
    median = float(valid.median())
    deviations = (valid - median).abs()
    mad = float(deviations.median())
    if mad > 1e-9:
        scores = 0.67448975 * (valid - median) / mad
        scoring_method = "median_absolute_deviation"
    else:
        spread = float(valid.std(ddof=1))
        if spread <= 1e-9:
            scores = valid * 0.0
            scoring_method = "zero_dispersion_guard"
        else:
            scores = (valid - median) / spread
            scoring_method = "standard_deviation_fallback"
    flagged_indices = scores.index[scores.abs() >= 3.5]
    flagged = grouped.loc[flagged_indices].copy()
    flagged["robust_score"] = scores.loc[flagged_indices].round(3)
    flagged["severity"] = np.where(flagged["robust_score"].abs() >= 6, "high", "medium")
    columns = ["department", "category", "actual", "budget", "variance", "variance_pct", "robust_score", "severity"]
    rows = flagged[columns].round(2).to_dict(orient="records")
    return {
        "detector": "robust_mad",
        "scoring_method": scoring_method,
        "sample_size": int(len(valid)),
        "threshold": 3.5,
        "median_variance_pct": round(median, 3),
        "mad": round(mad, 3),
        "anomalies": rows,
        "note": "Statistical outliers are review signals, not proof of fraud or error.",
    }
