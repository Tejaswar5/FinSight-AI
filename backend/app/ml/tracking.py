from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import BACKEND_ROOT

TRACKING_ROOT = BACKEND_ROOT / "data" / "ml_tracking"


def log_experiment(
    organization_id: int,
    model_name: str,
    params: dict[str, Any],
    metrics: dict[str, Any],
    artifact_path: str | None = None,
) -> dict:
    """Log to MLflow and its model registry when installed; retain a local audit fallback."""
    TRACKING_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        import mlflow
        from mlflow.tracking import MlflowClient

        tracking_uri = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{(TRACKING_ROOT / 'mlflow.db').as_posix()}")
        mlflow.set_tracking_uri(tracking_uri)
        mlflow.set_experiment(f"FinSight-Organization-{int(organization_id)}")
        with mlflow.start_run(run_name=model_name) as active_run:
            for key, value in params.items():
                if value is not None and isinstance(value, (str, int, float, bool)):
                    mlflow.log_param(str(key)[:250], value)
            for key, value in metrics.items():
                if isinstance(value, (int, float)) and value is not None:
                    mlflow.log_metric(str(key)[:250], float(value))
            metadata = {
                "organization_id": int(organization_id), "model_name": model_name,
                "params": params, "metrics": metrics,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            metadata_file = TRACKING_ROOT / f"run-{active_run.info.run_id}.json"
            metadata_file.write_text(json.dumps(metadata, indent=2, default=str), encoding="utf-8")
            mlflow.log_artifact(str(metadata_file), artifact_path="model")
            registry_name = f"FinSightForecastOrg{int(organization_id)}"
            registry_status = "not-created"
            model_artifact_uri = None
            if artifact_path and Path(artifact_path).is_file():
                mlflow.log_artifact(str(artifact_path), artifact_path="model_files")
                try:
                    suffix = Path(artifact_path).suffix.lower()
                    if suffix == ".pt":
                        import torch
                        from .financial_transformer import _torch_model
                        try:
                            checkpoint = torch.load(artifact_path, map_location="cpu", weights_only=True)
                        except TypeError:
                            checkpoint = torch.load(artifact_path, map_location="cpu")
                        model = _torch_model(int(checkpoint["window"]))
                        model.load_state_dict(checkpoint["state_dict"])
                        model.eval()
                        mlflow.pytorch.log_model(model, artifact_path="forecast_model")
                        model_artifact_uri = f"runs:/{active_run.info.run_id}/forecast_model"
                    elif suffix == ".keras":
                        import tensorflow as tf
                        model = tf.keras.models.load_model(artifact_path, compile=False)
                        mlflow.tensorflow.log_model(model, artifact_path="forecast_model")
                        model_artifact_uri = f"runs:/{active_run.info.run_id}/forecast_model"
                except Exception as exc:
                    registry_status = f"model-logging-unavailable: {str(exc)[:140]}"

            if model_artifact_uri:
                try:
                    client = MlflowClient()
                    try:
                        client.get_registered_model(registry_name)
                    except Exception:
                        client.create_registered_model(registry_name)
                    client.create_model_version(
                        name=registry_name,
                        source=model_artifact_uri,
                        run_id=active_run.info.run_id,
                    )
                    registry_status = "version-created"
                except Exception as exc:
                    registry_status = f"unavailable: {str(exc)[:160]}"
            return {
                "backend": "mlflow", "run_id": active_run.info.run_id,
                "tracking_uri": tracking_uri,
                "registered_model": registry_name if model_artifact_uri else None,
                "registry_status": registry_status,
            }
    except Exception as exc:
        local_file = TRACKING_ROOT / f"organization-{int(organization_id)}.jsonl"
        event = {
            "run_id": None, "backend": "local-jsonl-fallback", "model_name": model_name,
            "params": params, "metrics": metrics, "artifact_path": artifact_path,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "mlflow_error": str(exc)[:240],
        }
        with local_file.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, default=str) + "\n")
        return {"backend": "local-jsonl-fallback", "run_id": None, "registered_model": None, "registry_status": "MLflow package or tracking service unavailable"}
