from __future__ import annotations

import importlib.util
import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import MODEL_STORE_DIR
from ..models import AdvancedMLRun
from .financial_transformer import train_sequence_transformer
from .tracking import log_experiment

MODEL_ROOT = MODEL_STORE_DIR


def run_advanced_training(
    db: Session,
    organization_id: int,
    created_by: int | None,
    frame,
    metric: str = "actual",
    periods: int = 4,
    backend: str = "auto",
) -> dict:
    if metric not in {"actual", "budget", "revenue"}:
        raise ValueError("metric must be actual, budget or revenue")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    run_key = uuid.uuid4().hex[:10]
    org_dir = MODEL_ROOT / f"organization-{int(organization_id)}"
    if backend == "tensorflow":
        extension = ".keras"
    elif backend == "auto" and importlib.util.find_spec("torch") is None and importlib.util.find_spec("tensorflow") is not None:
        extension = ".keras"
    else:
        extension = ".pt"
    artifact_candidate = org_dir / f"forecast-{stamp}-{run_key}{extension}"
    result = train_sequence_transformer(frame, metric=metric, periods=periods, backend=backend, artifact_path=artifact_candidate)
    artifact_path = result.get("artifact_path")
    tracking = log_experiment(
        organization_id=organization_id,
        model_name=result["algorithm"],
        params={"metric": metric, "periods": periods, "backend": result["backend"], "device": result["device"], "training_points": result["training_points"]},
        metrics={key: result["evaluation"].get(key) for key in ("mae", "rmse", "mape_pct", "baseline_mae")},
        artifact_path=artifact_path,
    )

    prior_promoted = db.scalar(
        select(AdvancedMLRun).where(
            AdvancedMLRun.organization_id == organization_id,
            AdvancedMLRun.metric == metric,
            AdvancedMLRun.promoted.is_(True),
        ).order_by(AdvancedMLRun.created_at.desc()).limit(1)
    )
    candidate_mae = float(result["evaluation"]["mae"])
    baseline_mae = float(result["evaluation"].get("baseline_mae", float("inf")))
    prior_mae = float(json.loads(prior_promoted.evaluation_json).get("mae", float("inf"))) if prior_promoted else float("inf")
    promoted = bool(artifact_path and result["backend"] in {"pytorch", "tensorflow"} and candidate_mae <= baseline_mae and candidate_mae < prior_mae)
    active_model_path = (org_dir / f"active-forecast-{metric}{Path(artifact_path).suffix}") if promoted and artifact_path else None

    run = AdvancedMLRun(
        organization_id=organization_id, created_by=created_by,
        metric=metric, backend=result["backend"], algorithm=result["algorithm"],
        device=result["device"], evaluation_json=json.dumps(result["evaluation"], separators=(",", ":")),
        forecast_json=json.dumps(result["forecast"], separators=(",", ":")),
        feature_metadata_json=json.dumps(result["features"], separators=(",", ":")),
        artifact_path=str(artifact_path) if artifact_path else None,
        tracking_json=json.dumps(tracking, separators=(",", ":")), promoted=promoted,
    )
    db.add(run)
    db.flush()
    return {
        "run_id": run.id, "metric": metric, "backend": result["backend"],
        "device": result["device"], "algorithm": result["algorithm"],
        "training_points": result["training_points"], "validation_points": result["validation_points"],
        "history": result["history"], "forecast": result["forecast"],
        "evaluation": result["evaluation"], "features": result["features"],
        "artifact_path": str(artifact_path) if artifact_path else None,
        "tracking": tracking, "promoted": promoted,
        "active_model_path": str(active_model_path) if active_model_path else None,
        "warning": result["warning"],
    }


def serialize_advanced_run(run: AdvancedMLRun) -> dict:
    return {
        "id": run.id, "metric": run.metric, "backend": run.backend,
        "algorithm": run.algorithm, "device": run.device,
        "evaluation": json.loads(run.evaluation_json),
        "forecast": json.loads(run.forecast_json),
        "features": json.loads(run.feature_metadata_json),
        "artifact_path": run.artifact_path,
        "tracking": json.loads(run.tracking_json), "promoted": bool(run.promoted),
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }


def activate_promoted_model(organization_id: int, result: dict) -> str | None:
    """Atomically point the metric-specific active-model record at a committed run."""
    if not result.get("promoted") or not result.get("artifact_path"):
        return None
    metric = str(result["metric"])
    if metric not in {"actual", "budget", "revenue"}:
        raise ValueError("Unsupported metric for model promotion.")
    org_dir = MODEL_ROOT / f"organization-{int(organization_id)}"
    org_dir.mkdir(parents=True, exist_ok=True)
    source = Path(result["artifact_path"])
    if not source.is_file():
        raise FileNotFoundError("The validated candidate artifact is missing; model was not activated.")
    # A unique immutable artifact keeps the previous active model valid until the
    # small JSON pointer is atomically replaced. Metrics have separate model slots.
    active_model_path = org_dir / f"active-forecast-{metric}-run{int(result['run_id'])}{source.suffix}"
    staged_model = active_model_path.with_name(active_model_path.name + ".tmp")
    shutil.copy2(source, staged_model)
    staged_model.replace(active_model_path)
    active_metadata = {
        "organization_id": int(organization_id), "metric": metric,
        "algorithm": result["algorithm"], "backend": result["backend"],
        "device": result["device"], "mae": float(result["evaluation"]["mae"]),
        "artifact": str(active_model_path),
        "normalization": result.get("features", {}).get("normalization"),
        "validation_mae": result["evaluation"].get("mae"),
        "validation_rmse": result["evaluation"].get("rmse"),
        "run_id": int(result["run_id"]),
        "promoted_at": datetime.now(timezone.utc).isoformat(),
    }
    metadata_path = org_dir / f"active-model-{metric}.json"
    staged_metadata = metadata_path.with_name(metadata_path.name + ".tmp")
    staged_metadata.write_text(json.dumps(active_metadata, indent=2), encoding="utf-8")
    staged_metadata.replace(metadata_path)
    return str(active_model_path)


def activate_committed_promotion(db: Session, organization_id: int, result: dict) -> str | None:
    """Activate a committed candidate, then atomically update the database promotion flag.

    If the file-system activation fails, leave the prior promoted run untouched and
    mark the candidate as rejected rather than advertising a model that cannot load.
    """
    if not result.get("promoted"):
        return None
    run_id = int(result["run_id"])
    try:
        active_path = activate_promoted_model(organization_id, result)
    except Exception as exc:
        candidate = db.get(AdvancedMLRun, run_id)
        if candidate is not None:
            candidate.promoted = False
            db.commit()
        result["promoted"] = False
        result["promotion_error"] = str(exc)[:240]
        result["warning"] = (str(result.get("warning") or "") + " Model activation failed; the previous active model was retained.").strip()
        return None

    previous_runs = db.scalars(
        select(AdvancedMLRun).where(
            AdvancedMLRun.organization_id == organization_id,
            AdvancedMLRun.metric == result["metric"],
            AdvancedMLRun.id != run_id,
            AdvancedMLRun.promoted.is_(True),
        )
    ).all()
    for previous_run in previous_runs:
        previous_run.promoted = False
    db.commit()
    result["active_model_path"] = active_path
    return active_path
