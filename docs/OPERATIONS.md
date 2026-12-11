# Operations and recovery

## Local directories

- `backend/data/finsight.db`: SQLite workspace database, including financial records, document text and model-run metadata.
- `backend/data/vector_store/`: persistent ChromaDB or FAISS indexes when semantic indexing is enabled.
- `backend/data/models/`: candidate and promoted transformer artifacts, partitioned by organization and metric.
- `backend/data/ml_tracking/`: local MLflow SQLite store or JSONL fallback events.
- `backend/uploads/`: reserved for operational upload files; extracted document text is currently persisted in SQLite.
- Project `.env`: local secrets and settings, including `JWT_SECRET` and the production first-admin `BOOTSTRAP_SECRET`; never commit or share it.

These ML paths are ignored by Git and intentionally excluded from the release ZIP. Keep backups of model/index directories if you need to preserve trained models and document embeddings. The SQL records are not a substitute for backing up the corresponding model artifacts.

## Install the optional AI/ML stack

From the project root, run the standard setup first, then: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install-advanced-ml.ps1`. The optional stack includes PyTorch, TensorFlow, Hugging Face Transformers, Sentence Transformers, ChromaDB, FAISS, LangChain, LangGraph, MLflow, Evidently and APScheduler. This installation is large. Use the current PyTorch install selector to choose a wheel that matches your NVIDIA driver/CUDA setup if GPU acceleration is required.

The first embedding or FinBERT request may download model weights from Hugging Face. Keep enough disk space and network access available. `GET /api/ml/advanced/status` reports the installed optional packages and runtime device.

## Enable scheduled retraining

Scheduled retraining is off by default. Add these settings to the private project `.env` (not `.env.example`), restart the API, and check `GET /api/ml/advanced/retraining`:

```dotenv
AUTO_RETRAIN_ENABLED=true
RETRAIN_INTERVAL_HOURS=24
RETRAIN_METRIC=actual
RETRAIN_PERIODS=4
```

The scheduler runs one job per interval, requires six distinct periods for drift comparisons, evaluates each organization separately, and activates only neural candidates that beat the holdout naïve baseline and the prior promoted run. A failed model activation leaves the previously active model promoted. The built-in scheduler is intended for a single API process. For multi-worker or multi-replica deployment, keep this setting disabled and use one dedicated scheduler/worker process.

## Backup

The SQLite database contains workspace accounts, financial records, document text, sessions and audit history. Store backups in a private location with access controls; never include `.env` in a public archive.

The API startup creates the password-recovery credential table and applies an idempotent partial unique index for one active super administrator per workspace. The migration does not rewrite or delete existing users, financial records, documents, or audit history. If the existing database contains multiple active administrators in one workspace, startup stops with an explicit error instead of changing roles; resolve that condition from a verified backup before starting the API.

For Docker Compose, run this from the project root. It stops only the API while copying the database and upload directory, then starts the API again even if copying fails. The backup is placed outside the project so it cannot be committed accidentally:

```powershell
$backup = Join-Path $env:USERPROFILE ("FinSight-backups\FinSight-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
New-Item -ItemType Directory -Path $backup -Force | Out-Null
docker compose stop backend
if ($LASTEXITCODE -ne 0) { throw "Could not stop the backend; no backup was copied." }
try {
    Copy-Item -LiteralPath .\backend\data\finsight.db -Destination $backup
    Copy-Item -LiteralPath .\backend\uploads -Destination (Join-Path $backup "uploads") -Recurse
} finally {
    docker compose start backend
    if ($LASTEXITCODE -ne 0) { Write-Warning "The backup copy finished, but the backend did not restart. Check docker compose ps." }
}
```

For a local, non-Docker API, stop the Uvicorn process before copying those same paths. Back up `backend/data/models`, `backend/data/vector_store` and `backend/data/ml_tracking` separately when retaining trained models, embeddings or tracking history. Keep a database backup and its corresponding model/index backups together.

## Recover the existing super administrator

The application has no anonymous or administrator-initiated API for resetting the super administrator. The local SQLite CLI never creates an administrator. It lists existing administrator IDs and login identifiers without password hashes; recovery requires selecting the existing account and typing `RECOVER <ID>` before changing anything.

For Docker Compose, run from the project root. First identify the existing account:

```powershell
docker compose run --rm --no-deps backend python -m app.recover_super_admin --list
```

Then stop the API so only the recovery CLI writes to the database, run the interactive recovery, and restart the API:

```powershell
docker compose stop backend
if ($LASTEXITCODE -ne 0) { throw "Could not stop the backend." }
try {
    docker compose run --rm --no-deps backend python -m app.recover_super_admin
    if ($LASTEXITCODE -ne 0) { throw "Super administrator recovery failed." }
} finally {
    docker compose start backend
    if ($LASTEXITCODE -ne 0) { Write-Warning "The API did not restart; check docker compose ps." }
}
```

For a local, non-Docker installation, stop Uvicorn first, then use the same Python environment and database configuration as the API:

```powershell
Set-Location .\backend
.\.venv\Scripts\Activate.ps1
python -m app.recover_super_admin --list
python -m app.recover_super_admin
```

The interactive recovery asks for the existing administrator ID, a new username or email address, and typed confirmation. It then prompts twice for the new password using hidden terminal input. It updates the selected account's identifier and password hash, preserves that account's ID, workspace and administrator role, ensures that account remains the sole active administrator, revokes its existing sessions, and records a credential-free audit event. It does not create an account or remove workspace data. Identifiers must be unique within the workspace. Do not run it against an unverified database path.

After recovery, sign in at the normal FinSight login screen with the new identifier and password. The new login identifier is stored in the existing unique `users.email` column; no user-table rebuild or migration is needed.

For ordinary active users, the authenticated super administrator can issue a one-time credential from **User & access control**. Verify the person's identity out of band before sharing it. The credential is displayed once, expires after 15 minutes, and must be redeemed with the user's username/email and a new password. No external email account or delivery service is required.

## Reset demo workspace

There is no automatic destructive reset command. To reset a local development workspace, stop the API and back up then manually move `backend/data/finsight.db`; the next API start recreates demo rows. This discards accounts, documents, audit logs and imported data. It does not automatically delete vector indexes or trained artifacts; remove those separately only when intentionally resetting that workspace.

## Docker

Compose persists SQLite via `./backend/data:/app/data` and uses only backend + frontend containers. Registration, authentication and account recovery require no email delivery configuration or external email service. Public registration is available after the first administrator bootstraps the workspace; each successful registration creates an active ordinary user immediately. `docker compose down` stops containers but preserves the bind-mounted database. Advanced ML packages are not installed in the standard backend image. To run advanced local ML in Docker, build a custom backend image from `backend/requirements-ml.txt` and provision persistent storage and compatible GPU passthrough explicitly.

## Troubleshooting

- `401`: sign in again; tokens expire according to `JWT_EXPIRE_MINUTES`.
- Product features are available to all authenticated workspace members; dataset imports replace shared workspace data.
- `403`: endpoint requires an administrator role.
- `422` from transformer training: check selected metric and make sure there are at least eight distinct reporting periods for a neural Transformer. Auto mode uses the statistical baseline for shorter histories.
- `404` from advanced forecast: no promoted neural model is available for the selected metric in this workspace. Train a candidate first; it must pass the promotion gate.
- Sentiment endpoint `503`: install advanced dependencies and ensure Hugging Face model access is available.
- Semantic retrieval falls back to lexical: check that Sentence Transformers and the selected vector backend are installed and the embedding model downloaded.
- Scheduler enabled but not running: check APScheduler installation and the returned startup error.
- Frontend proxy errors: verify API is running and Vite on `http://localhost:5173`. Local FastAPI defaults to `http://127.0.0.1:8000`; when using the API behind the Compose frontend, set `VITE_API_PROXY_TARGET=http://127.0.0.1:3000` before starting Vite.
- SQLite locked errors: ensure only one API worker is writing to the same SQLite file. Use PostgreSQL with migrations for multi-worker production.
