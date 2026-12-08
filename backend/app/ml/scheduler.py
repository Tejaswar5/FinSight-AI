from __future__ import annotations

import os
import threading

from sqlalchemy import select

from ..database import SessionLocal
from ..finance import records_dataframe
from ..models import Organization
from .service import activate_committed_promotion, run_advanced_training

_scheduler = None
_lock = threading.Lock()
_last_error: str | None = None


def _scheduled_retraining_job() -> None:
    """Run isolated training attempts per organization; one bad workspace must not block others."""
    global _last_error
    failures: list[str] = []
    try:
        with SessionLocal() as db:
            organization_ids = [int(value) for value in db.scalars(select(Organization.id)).all()]
            for organization_id in organization_ids:
                try:
                    frame = records_dataframe(db, organization_id)
                    if frame.empty:
                        continue
                    result = run_advanced_training(
                        db=db, organization_id=organization_id, created_by=None,
                        frame=frame, metric=os.getenv("RETRAIN_METRIC", "actual"),
                        periods=int(os.getenv("RETRAIN_PERIODS", "4")), backend="auto",
                    )
                    db.commit()
                    if result.get("promoted"):
                        activate_committed_promotion(db, organization_id, result)
                        if result.get("promotion_error"):
                            failures.append(f"organization {organization_id}: {result['promotion_error'][:180]}")
                except Exception as exc:
                    db.rollback()
                    failures.append(f"organization {organization_id}: {str(exc)[:180]}")
        _last_error = "; ".join(failures)[:300] if failures else None
    except Exception as exc:
        _last_error = str(exc)[:300]


def start_retraining_scheduler() -> dict:
    global _scheduler
    enabled = os.getenv("AUTO_RETRAIN_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
    if not enabled:
        return scheduler_status()
    with _lock:
        if _scheduler is not None and _scheduler.running:
            return scheduler_status()
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            hours = max(1, min(int(os.getenv("RETRAIN_INTERVAL_HOURS", "24")), 720))
            _scheduler = BackgroundScheduler(timezone="UTC", daemon=True)
            _scheduler.add_job(_scheduled_retraining_job, "interval", hours=hours, id="finsight-automated-retraining", replace_existing=True, max_instances=1, coalesce=True)
            _scheduler.start()
        except Exception as exc:
            _scheduler = None
            return {"enabled": True, "running": False, "error": str(exc)[:240], "interval_hours": None, "last_error": _last_error}
    return scheduler_status()


def stop_retraining_scheduler() -> None:
    global _scheduler
    with _lock:
        if _scheduler is not None:
            try:
                _scheduler.shutdown(wait=False)
            except Exception:
                pass
            _scheduler = None


def scheduler_status() -> dict:
    enabled = os.getenv("AUTO_RETRAIN_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
    return {
        "enabled": enabled,
        "running": bool(_scheduler is not None and _scheduler.running),
        "interval_hours": max(1, min(int(os.getenv("RETRAIN_INTERVAL_HOURS", "24")), 720)) if enabled else None,
        "last_error": _last_error,
        "promotion_policy": "Promote only if a neural model beats the holdout naive baseline and improves on the current promoted run.",
    }
