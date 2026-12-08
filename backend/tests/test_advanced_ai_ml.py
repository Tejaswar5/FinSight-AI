from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from conftest import auth, bootstrap


def _premium_token(client):
    admin_token, _ = bootstrap(client)
    client.post(
        "/api/admin/users",
        headers=auth(admin_token),
        json={
            "email": "advanced@example.com",
            "full_name": "Advanced User",
            "password": "Advanced-User-Password-123!",
            "role": "user",
            "plan": "premium",
        },
    )
    login = client.post(
        "/api/auth/login",
        json={"email": "advanced@example.com", "password": "Advanced-User-Password-123!"},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def _series_frame(periods: int = 10) -> pd.DataFrame:
    # Deliberately reverse input order to verify chronological sorting before training.
    return pd.DataFrame([
        {
            "department": "Operations",
            "category": "Cloud",
            "period": f"{2025 + (index - 1) // 4}-Q{((index - 1) % 4) + 1}",
            "budget": 1000 + index * 40,
            "actual": 1050 + index * 45,
            "revenue": 1800 + index * 75,
        }
        for index in range(periods, 0, -1)
    ])


def test_capability_report_has_all_optional_components():
    from app.ml.capabilities import get_capabilities

    result = get_capabilities()
    expected = {
        "pytorch", "tensorflow", "transformers", "sentence_transformers",
        "chromadb", "faiss", "langchain", "langgraph", "mlflow",
        "evidently", "apscheduler",
    }
    assert expected.issubset(result["packages"])
    assert "deep_learning" in result["features"]
    assert "hybrid_rag" in result["features"]
    assert result["device"]["device"] in {"cpu", "cuda"}


def test_advanced_api_status_and_authorization(client):
    admin_token, _ = bootstrap(client)
    status = client.get("/api/ml/advanced/status", headers=auth(admin_token))
    assert status.status_code == 200, status.text
    body = status.json()
    assert "pytorch" in body["packages"]
    assert "langgraph" in body["packages"]
    assert "promotion_policy" in body["retraining"]

    client.post(
        "/api/admin/users",
        headers=auth(admin_token),
        json={
            "email": "advanced-standard@example.com",
            "full_name": "Standard User",
            "password": "Standard-User-Password-123!",
            "role": "user",
            "plan": "standard",
        },
    )
    standard_token = client.post(
        "/api/auth/login",
        json={"email": "advanced-standard@example.com", "password": "Standard-User-Password-123!"},
    ).json()["access_token"]
    assert client.get("/api/ml/advanced/status", headers=auth(standard_token)).status_code == 402
    assert client.post("/api/ml/advanced/train", headers=auth(standard_token)).status_code == 402


def test_advanced_baseline_run_is_persisted_without_false_promotion(client, monkeypatch):
    token = _premium_token(client)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "")
    response = client.post(
        "/api/ml/advanced/train?metric=actual&periods=3&backend=baseline",
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["backend"] == "numpy-baseline"
    assert result["run_id"] > 0
    assert len(result["forecast"]) == 3
    assert result["promoted"] is False
    assert result["artifact_path"] is None

    listed = client.get("/api/ml/advanced/runs", headers=auth(token))
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == result["run_id"]
    assert listed.json()[0]["promoted"] is False


def test_active_forecast_requires_a_promoted_model(client):
    token = _premium_token(client)
    response = client.get("/api/ml/advanced/forecast?metric=actual&periods=2", headers=auth(token))
    assert response.status_code == 404
    assert "Train and promote" in response.json()["detail"]


def test_drift_monitoring_returns_a_safe_result(client):
    token = _premium_token(client)
    response = client.post("/api/ml/advanced/drift", headers=auth(token))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in {"stable", "drift_detected", "insufficient_data"}
    assert isinstance(body["features"], list)
    assert body["method"] == "population_stability_index" or body["status"] == "insufficient_data"


def test_psi_is_finite_and_detects_a_large_distribution_shift():
    from app.ml.drift import population_stability_index

    stable = population_stability_index(np.arange(1, 101), np.arange(1, 101))
    shifted = population_stability_index(np.arange(1, 101), np.arange(1001, 1101))
    assert np.isfinite(stable)
    assert stable < 0.05
    assert shifted > stable


def test_advanced_transformer_sorting_and_saved_inference(tmp_path):
    if importlib.util.find_spec("torch") is None:
        pytest.skip("PyTorch optional dependency is not installed in this test environment.")

    from app.ml.financial_transformer import (
        _series,
        forecast_saved_transformer,
        train_pytorch_transformer,
    )

    frame = _series_frame(10)
    labels, values = _series(frame, "actual")
    assert labels == [f"{2025 + (i - 1) // 4}-Q{((i - 1) % 4) + 1}" for i in range(1, 11)]
    assert np.all(np.diff(values) > 0)

    artifact = tmp_path / "financial-transformer.pt"
    trained = train_pytorch_transformer(frame, metric="actual", periods=2, epochs=12, artifact_path=artifact)
    assert trained["backend"] == "pytorch"
    assert trained["device"] in {"cpu", "cuda"}
    assert trained["artifact_path"] == str(artifact)
    assert artifact.is_file()
    assert len(trained["forecast"]) == 2
    assert trained["evaluation"]["validation_strategy"] == "chronological_holdout"

    inferred = forecast_saved_transformer(
        frame,
        "actual",
        2,
        {
            "backend": "pytorch",
            "artifact": str(artifact),
            "algorithm": trained["algorithm"],
            "validation_mae": trained["evaluation"]["mae"],
            "validation_rmse": trained["evaluation"]["rmse"],
        },
    )
    assert inferred["backend"] == "pytorch"
    assert len(inferred["forecast"]) == 2
    assert all(point["upper_bound"] >= point["value"] >= point["lower_bound"] for point in inferred["forecast"])


def test_vector_backend_can_be_explicitly_disabled(monkeypatch):
    from app.ml.vector_store import create_vector_store

    monkeypatch.setenv("VECTOR_STORE_BACKEND", "lexical")
    assert create_vector_store() is None


def test_sentiment_rejects_blank_text_without_loading_optional_model():
    from app.ml.financial_transformer import analyze_financial_sentiment

    with pytest.raises(ValueError, match="Text is required"):
        analyze_financial_sentiment("   ")


def test_scheduled_retraining_continues_after_one_organization_fails(monkeypatch):
    from app.ml import scheduler

    class FakeDB:
        def __init__(self):
            self.commits = 0
            self.rollbacks = 0
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False
        def scalars(self, _query):
            return type("Rows", (), {"all": lambda _self: [1, 2]})()
        def commit(self):
            self.commits += 1
        def rollback(self):
            self.rollbacks += 1

    fake_db = FakeDB()
    monkeypatch.setattr(scheduler, "SessionLocal", lambda: fake_db)
    def fake_frame(_db, organization_id):
        if organization_id == 1:
            raise RuntimeError("invalid source data")
        return pd.DataFrame({"period": ["2025-Q1", "2025-Q2"]})
    monkeypatch.setattr(scheduler, "records_dataframe", fake_frame)
    trained = []
    def fake_train(**kwargs):
        trained.append(kwargs["organization_id"])
        return {"promoted": False}
    monkeypatch.setattr(scheduler, "run_advanced_training", fake_train)
    monkeypatch.setenv("RETRAIN_METRIC", "actual")
    monkeypatch.setenv("RETRAIN_PERIODS", "4")

    scheduler._scheduled_retraining_job()

    assert trained == [2]
    assert fake_db.commits == 1
    assert fake_db.rollbacks == 1
    assert "organization 1" in (scheduler._last_error or "")


def test_drift_aggregates_and_orders_distinct_periods_chronologically():
    from app.ml.drift import detect_drift

    frame = pd.DataFrame([
        {"period": f"{2024 + (index - 1) // 4}-Q{((index - 1) % 4) + 1}",
         "budget": 1000 + index * 20, "actual": 980 + index * 18}
        for index in range(8, 0, -1)
    ])
    result = detect_drift(frame)
    assert result["status"] in {"stable", "drift_detected"}
    assert result["reference_periods"] == ["2024-Q1", "2024-Q2", "2024-Q3", "2024-Q4", "2025-Q1"]
    assert result["current_periods"] == ["2025-Q2", "2025-Q3", "2025-Q4"]
    assert result["method"] == "population_stability_index"


def test_drift_validates_configuration_and_requires_distinct_periods():
    from app.ml.drift import detect_drift

    with pytest.raises(ValueError, match="reference_fraction"):
        detect_drift(pd.DataFrame(), reference_fraction=1.0)
    with pytest.raises(ValueError, match="threshold"):
        detect_drift(pd.DataFrame(), threshold=0)
    insufficient = detect_drift(pd.DataFrame({"period": ["2025-Q1"], "actual": [10]}))
    assert insufficient["status"] == "insufficient_data"
    assert insufficient["method"] == "population_stability_index"


def test_hybrid_retrieval_keeps_lexical_fallback_and_source_metadata(monkeypatch):
    from app.ml import hybrid_rag

    expected = [{"score": 2.0, "document_id": 7, "source": "budget.md", "chunk": 0, "content": "Budget variance policy"}]
    monkeypatch.setattr(hybrid_rag, "search_documents", lambda *_args, **_kwargs: expected)
    monkeypatch.setattr(hybrid_rag, "create_vector_store", lambda: None)
    result, backend = hybrid_rag.hybrid_search_documents(object(), 3, "budget variance", limit=5)
    assert len(result) == 1
    assert result[0]["document_id"] == 7
    assert result[0]["retrieval"] == "lexical"
    assert backend == "lexical-only"


def test_tracking_writes_a_local_fallback_record_when_mlflow_is_unavailable(tmp_path, monkeypatch):
    from app.ml import tracking

    monkeypatch.setattr(tracking, "TRACKING_ROOT", tmp_path)
    result = tracking.log_experiment(9, "unit-test-model", {"epochs": 3}, {"mae": 1.25})
    assert result["backend"] in {"local-jsonl-fallback", "mlflow"}
    if result["backend"] == "local-jsonl-fallback":
        record = tmp_path / "organization-9.jsonl"
        assert record.is_file()
        assert '"model_name": "unit-test-model"' in record.read_text(encoding="utf-8")


def test_lexical_vector_fallback_and_unknown_backend(monkeypatch):
    from app.ml.vector_store import create_vector_store, delete_document_vectors, index_document_chunks

    monkeypatch.setenv("VECTOR_STORE_BACKEND", "lexical")
    result = index_document_chunks(2, 10, "report.txt", ["budget forecast"])
    assert result["indexed"] is False
    assert result["backend"] == "lexical"
    delete_document_vectors(2, 10)
    monkeypatch.setenv("VECTOR_STORE_BACKEND", "unsupported")
    with pytest.raises(ValueError, match="VECTOR_STORE_BACKEND"):
        create_vector_store()


def test_transformer_baseline_backend_and_series_validation():
    from app.ml.financial_transformer import _series, train_sequence_transformer

    frame = _series_frame(8)
    result = train_sequence_transformer(frame, metric="actual", periods=2, backend="baseline")
    assert result["backend"] == "numpy-baseline"
    assert len(result["forecast"]) == 2
    with pytest.raises(ValueError, match="metric"):
        _series(frame, "not-a-metric")
    with pytest.raises(ValueError, match="At least four"):
        _series(frame.head(3), "actual")
    with pytest.raises(ValueError, match="backend"):
        train_sequence_transformer(frame, backend="unsupported")


def test_promotion_activation_failure_keeps_previous_model_promoted(client, monkeypatch):
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.models import AdvancedMLRun, Organization
    from app.ml import service

    bootstrap(client)
    with SessionLocal() as db:
        organization_id = db.scalar(select(Organization.id))
        prior = AdvancedMLRun(
            organization_id=organization_id, created_by=None, metric="actual",
            backend="pytorch", algorithm="old-model", device="cpu",
            evaluation_json='{"mae": 5}', forecast_json='[]',
            feature_metadata_json='{}', artifact_path="old.pt", tracking_json='{}', promoted=True,
        )
        candidate = AdvancedMLRun(
            organization_id=organization_id, created_by=None, metric="actual",
            backend="pytorch", algorithm="new-model", device="cpu",
            evaluation_json='{"mae": 3}', forecast_json='[]',
            feature_metadata_json='{}', artifact_path="new.pt", tracking_json='{}', promoted=True,
        )
        db.add_all([prior, candidate])
        db.commit()
        candidate_id = candidate.id

        def fail_activation(*_args, **_kwargs):
            raise OSError("model store is read-only")
        monkeypatch.setattr(service, "activate_promoted_model", fail_activation)
        result = {"run_id": candidate_id, "metric": "actual", "promoted": True, "warning": "candidate warning"}
        assert service.activate_committed_promotion(db, organization_id, result) is None
        db.refresh(prior)
        db.refresh(candidate)
        assert prior.promoted is True
        assert candidate.promoted is False
        assert result["promoted"] is False
        assert "activation failed" in result["warning"].lower()


def test_successful_promotion_activation_replaces_pointer_and_demotes_old_run(client, tmp_path, monkeypatch):
    import json
    from sqlalchemy import select
    from app.database import SessionLocal
    from app.models import AdvancedMLRun, Organization
    from app.ml import service

    bootstrap(client)
    monkeypatch.setattr(service, "MODEL_ROOT", tmp_path)
    artifact = tmp_path / "candidate.pt"
    artifact.write_bytes(b"unit-test-model-artifact")
    with SessionLocal() as db:
        organization_id = db.scalar(select(Organization.id))
        prior = AdvancedMLRun(
            organization_id=organization_id, created_by=None, metric="actual",
            backend="pytorch", algorithm="old-model", device="cpu",
            evaluation_json='{"mae": 5}', forecast_json='[]',
            feature_metadata_json='{}', artifact_path="old.pt", tracking_json='{}', promoted=True,
        )
        candidate = AdvancedMLRun(
            organization_id=organization_id, created_by=None, metric="actual",
            backend="pytorch", algorithm="new-model", device="cpu",
            evaluation_json='{"mae": 3}', forecast_json='[]',
            feature_metadata_json='{"normalization":{"mean":1,"std":2,"window":2}}',
            artifact_path=str(artifact), tracking_json='{}', promoted=True,
        )
        db.add_all([prior, candidate])
        db.commit()
        candidate_id = candidate.id
        result = {
            "run_id": candidate_id, "metric": "actual", "promoted": True,
            "artifact_path": str(artifact), "algorithm": "new-model", "backend": "pytorch",
            "device": "cpu", "evaluation": {"mae": 3, "rmse": 4},
            "features": {"normalization": {"mean": 1, "std": 2, "window": 2}},
        }
        active_path = service.activate_committed_promotion(db, organization_id, result)
        db.refresh(prior)
        db.refresh(candidate)
        metadata = json.loads((tmp_path / f"organization-{organization_id}" / "active-model-actual.json").read_text())
        assert active_path and Path(active_path).is_file()
        assert metadata["run_id"] == candidate_id
        assert candidate.promoted is True
        assert prior.promoted is False
        assert result["active_model_path"] == active_path


def test_auto_backend_uses_baseline_until_eight_periods_are_available():
    from app.ml.financial_transformer import train_sequence_transformer

    short_history = _series_frame(4)
    result = train_sequence_transformer(short_history, metric="actual", periods=2, backend="auto")
    assert result["backend"] == "numpy-baseline"
    assert result["features"]["automatic_backend_fallback"] == "insufficient_history_to_baseline"
    assert "eight distinct reporting periods" in result["warning"]
    with pytest.raises(ValueError, match="At least eight distinct"):
        train_sequence_transformer(short_history, metric="actual", periods=2, backend="pytorch")
