# FinSight AI/ML design

## Core application

The existing FastAPI backend and React frontend remain the application shell. Financial data is imported and validated in the backend, stored in the SQL workspace, and filtered by `organization_id`. Deterministic finance functions remain authoritative for totals, variance, scenarios and exception calculations. Optional language models may explain results but do not become a source of financial arithmetic.

## Advanced capability modules

Advanced modules live under `backend/app/ml/` and are loaded lazily. The normal app does not need the full ML stack to start.

| Area | Module | Implementation and fallback |
|---|---|---|
| Runtime capability detection | `capabilities.py` | Checks optional distributions and identifies CUDA or CPU |
| Embeddings | `embeddings.py` | Finance-tuned Sentence Transformers, normalized embeddings, lazy model download |
| Vector storage | `vector_store.py` | Persistent ChromaDB preferred in `auto`; FAISS per-organization indexes are selectable; lexical-only mode remains available |
| Hybrid retrieval | `hybrid_rag.py` | SQL lexical retrieval + vector similarity, reciprocal-rank fusion, optional CrossEncoder reranking and LangChain document envelope |
| Financial sequence model | `financial_transformer.py` | PyTorch `TransformerEncoder`, TensorFlow Keras `MultiHeadAttention`, chronological validation, baseline fallback and artifact inference |
| Financial text classifier | `financial_transformer.py` | Hugging Face FinBERT pipeline with cached model instance and GPU/CPU selection |
| Multi-agent flow | `agents.py` | LangGraph intent, research, finance and response nodes; deterministic four-stage fallback |
| Run tracking | `tracking.py` | MLflow run/metric/artifact logging, flavor-logged PyTorch/Keras model artifacts and best-effort registry versions; JSONL fallback if MLflow is unavailable |
| Drift monitoring | `drift.py` | Period-level Population Stability Index (PSI) and optional Evidently `DataDriftPreset` report |
| Training orchestration | `service.py` | Stores run metadata, compares to naïve baseline, and promotes only a qualifying neural candidate |
| Scheduled retraining | `scheduler.py` | APScheduler interval job; disabled until explicitly enabled |

## Financial transformer workflow

1. Aggregate the chosen numeric measure by reporting period. Period labels are chronologically sorted when recognizable; otherwise a natural-label order is used.
2. Normalize using training-window statistics only.
3. Split the latest observations into a chronological holdout. No random shuffling is used.
4. Train a compact rolling-window TransformerEncoder with PyTorch, or the Keras attention model when explicitly selected. In `auto`, PyTorch is preferred, then TensorFlow, then the existing NumPy forecasting baseline.
5. Compare holdout MAE with a last-observation naïve baseline.
6. Persist a candidate artifact and audit metadata. A neural candidate is promoted only when it does not lose to the naïve baseline and improves on the currently promoted model for the same organization and metric.
7. After the database transaction commits, activate an immutable metric-specific artifact and atomically replace the model metadata pointer.
8. `/api/ml/advanced/forecast` loads the promoted artifact for inference.

The sample demo has only four reporting periods. Auto mode therefore selects the statistical baseline and refuses to fit a neural Transformer until at least eight distinct periods are available. Use multiple years of monthly or weekly data and rolling-origin backtests before relying on any forecasts.

## Hybrid RAG and tenant isolation

SQL remains the source of truth for uploaded documents. New chunks are indexed best-effort in the configured vector store. Failed model downloads or missing vector dependencies do not block document uploads or lexical search. Semantic hits are checked against document IDs still present in the requesting organization before they are returned. Chroma uses organization metadata filters; FAISS stores one index and metadata file per organization.

RRF combines lexical and semantic result rankings. CrossEncoder reranking is optional. LangChain wraps retrieved chunks as `Document` objects where installed. The multi-agent workflow always executes bounded intent, research, deterministic finance and response stages; it has no arbitrary shell, transaction or database mutation tools.

## Drift monitoring and retraining

Drift is measured over ordered period aggregates, not arbitrary rows. PSI is calculated per supported numeric measure and compared with a configurable threshold. Evidently is an optional richer report; PSI remains the fallback. APScheduler runs at a configured interval only when `AUTO_RETRAIN_ENABLED=true`. Each organization is trained separately and candidate promotion uses the same holdout/baseline gate. In multi-process production deployments, run exactly one scheduler worker or move scheduling to a dedicated worker service to avoid duplicate jobs.

## Hardware and dependency policy

PyTorch chooses CUDA only when `torch.cuda.is_available()` is true and retries on CPU if CUDA initialization/training fails. TensorFlow selects an available GPU using its runtime; native Windows TensorFlow is CPU-only in supported current releases, while Linux/WSL2 is the typical route for TensorFlow GPU deployments. The local Windows setup uses Python 3.12. Heavy packages and model weights are optional and are not downloaded by the ordinary setup script.

## Safety and quality limits

Forecasts are planning estimates, not guarantees or investment recommendations. Historical holdout scores based on a handful of periods are unstable. Drift flags signal changes in data distribution; they do not prove data corruption or model failure. FinBERT labels are language-model outputs, not trading signals. Review third-party model-weight licenses (some are non-commercial) before using them in a commercial product. Review data quality, features, model performance and domain context before financially material use.
