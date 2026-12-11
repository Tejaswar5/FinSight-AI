# Advanced AI/ML stack

## Architecture

FinSight keeps the existing FastAPI/React application and deterministic finance calculations as the trusted numeric source of truth. Advanced ML integrations are isolated under `backend/app/ml/` and imported lazily. This means the ordinary dashboard, sign-in, reports and baseline forecast still run when optional ML packages are not installed.

| Capability | Implementation |
|---|---|
| PyTorch | Rolling-window `TransformerEncoder` financial forecast model; CUDA detection with CPU fallback |
| TensorFlow | Keras `MultiHeadAttention` financial sequence model as an alternative backend |
| Hugging Face | FinBERT financial sentiment endpoint (`ProsusAI/finbert` by default) |
| Sentence Transformers | Lazy embedding model, normalized vectors, configurable model name |
| ChromaDB | Persistent vector collection with organization metadata filters |
| FAISS | Optional per-organization persisted similarity index |
| Hybrid RAG | BM25-style lexical results + dense vector results fused using reciprocal-rank fusion; optional CrossEncoder reranker |
| LangChain | `Document` and `RunnableLambda` retrieval pipeline integration |
| LangGraph | Intent, research, finance and response agents; deterministic fallback if not installed |
| MLflow | Parameter/metric/artifact logging and best-effort registered model version creation |
| Evidently | Optional data drift report; Population Stability Index remains a dependency-light fallback |
| APScheduler | Optional interval retraining; disabled unless explicitly enabled |

## Install

Run the normal setup first, then install the optional stack from the project root in PowerShell:

```powershell
.\scripts\setup-local.ps1
.\scripts\install-advanced-ml.ps1
```

The advanced requirements are intentionally separate from `requirements.txt` because PyTorch, TensorFlow, ChromaDB, FAISS, MLflow and transformer dependencies make the installation much larger. The base NumPy version is pinned below TensorFlow's current `<2.2` constraint for Python 3.12 compatibility. TensorFlow on native Windows uses CPU; its upstream documentation notes native-Windows GPU support ended after TensorFlow 2.10. PyTorch uses CUDA only when the installed wheel and local NVIDIA driver expose a working CUDA runtime. Otherwise PyTorch selects CPU.

For a CUDA-specific PyTorch installation, use the current selector at <https://pytorch.org/get-started/locally/> and the command it generates for the installed Windows/Python/CUDA combination. Do not install a random CUDA wheel.

## Model downloads and data

The packages install first. Pretrained model weights are downloaded only when the relevant feature is first invoked. Defaults are the finance-tuned Sentence Transformer `baconnier/Finance_embedding_small_en-V1.5`, the `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker, and `ProsusAI/finbert` sentiment classifier; set `EMBEDDING_MODEL`, `RERANKER_MODEL`, or `FINANCIAL_SENTIMENT_MODEL` to change them. Model-weight licenses are separate from the code licenses: review the model cards before commercial use, especially the default FinBERT model card. Keep organization finance documents in the private workspace and never commit model caches, model artifacts, vector indexes, `.env`, databases or user uploads.

Model references: [Finance embedding model card](https://huggingface.co/baconnier/Finance_embedding_small_en-V1.5) and [ProsusAI FinBERT model card](https://huggingface.co/ProsusAI/finbert).

## API

All advanced endpoints require a signed-in workspace account. Access to these endpoints is not restricted by account tier. Package-backed model capabilities still depend on the optional AI/ML dependencies:

- `GET /api/ml/advanced/status` — installed package, GPU/CPU and scheduler status.
- `POST /api/ml/advanced/train?metric=actual&periods=4&backend=auto` — train, chronologically validate, log and evaluate a model. `backend` accepts `auto`, `pytorch`, `tensorflow` or `baseline`.
- `GET /api/ml/advanced/runs` — organization-scoped run history.
- `POST /api/ml/advanced/drift` — compares earlier and recent workspace data using PSI and optionally Evidently.
- `POST /api/ml/advanced/sentiment` — FinBERT analysis; body: `{"text":"...financial text..."}`.
- `GET /api/ml/advanced/retraining` — scheduler state.
- `POST /api/ml/advanced/retraining/run` — immediate admin-only retraining run.

Document ingestion updates SQL first and best-effort indexes vector chunks. If vector packages or model weights are unavailable, document upload and lexical retrieval continue to work. Search remains organization-scoped; stale vector entries are checked against current SQL document IDs.

## Retraining and promotion policy

Scheduled retraining is disabled by default. Set these in the backend `.env` and restart the API to enable it:

```dotenv
AUTO_RETRAIN_ENABLED=true
RETRAIN_INTERVAL_HOURS=24
RETRAIN_METRIC=actual
RETRAIN_PERIODS=4
```

The scheduler trains each organization separately and records an error for a failed workspace without preventing later workspaces from being evaluated. Drift monitoring requires at least six distinct reporting periods so the reference and current windows are meaningful. A neural model is promoted only when its chronological holdout MAE is no worse than the naïve last-value baseline and improves on the currently promoted model for that metric. A rejected candidate remains in the run history; it never replaces the active model. The included demo dataset has only four quarters, so auto mode uses the statistical baseline rather than fitting a neural Transformer, and the advanced drift view correctly reports insufficient history. Use multiple years of monthly/weekly history for serious evaluation.

## Validation caveats

The deep model is an engineering baseline, not a production financial forecasting guarantee. Small samples can overfit, and PSI is a monitoring signal rather than proof that a model is invalid. Validate model quality by time-based backtesting, compare domain baselines, review features for leakage, and require human approval for financially material use. FinBERT sentiment is not an investment recommendation.
