# Release package contents

This source release is **FinSight AI Enterprise 3.1.0**. It extends the uploaded `FinSight-AI-main` source archive while retaining the existing FastAPI/React application, finance UI theme and included finance image assets. The older uploaded Enterprise ZIP variants were duplicates and were not used as a replacement baseline.

The release contains the complete backend and frontend source, SQLAlchemy models, SQL reference migrations, demo financial data, API and advanced ML tests, Windows setup and advanced-install scripts, Docker Compose configuration, GitHub Actions CI/CD, project documentation, the AI Operations dashboard, and the premium finance imagery already present in the source package.

Advanced AI/ML functionality is implemented as optional modules under `backend/app/ml/`. The release includes PyTorch and TensorFlow training backends, Hugging Face FinBERT, Sentence Transformers, ChromaDB and FAISS adapters, hybrid retrieval with optional reranking, LangChain retrieval envelopes, LangGraph multi-agent orchestration, MLflow tracking/registry hooks, Evidently/PSI drift monitoring and APScheduler retraining. Optional dependency checks and deterministic fallbacks keep the base project operational without these large packages.

`PROJECT_MANIFEST.sha256` contains a SHA-256 checksum for every other packaged file. From the extracted project root, verify the package with:

```powershell
python .\scripts\verify-package.py
```

The archive excludes private `.env` files, local databases, uploaded documents, model weights, vector indexes, MLflow stores, Python virtual environments, `node_modules`, generated frontend builds, logs, bytecode and test caches. Create a private `.env` with `scripts/setup-local.ps1` after extraction.
