# FinSight AI Enterprise 3.1.0

A local-first financial planning and intelligence workspace built on the uploaded `FinSight-AI-main` source. This release retains the existing finance analytics, authentication, organization-scoped persistence, document workflows, reports and React UI, and adds an optional advanced AI/ML stack with financial transformers, hybrid RAG, multi-agent orchestration, model tracking, drift monitoring, retraining and GPU/CPU runtime support.

Unreleased maintenance changes and release gates are tracked in [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md).
Latest local verification results and remaining release blockers are recorded in [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Storage-conscious design

The default setup is deliberately lightweight. It does **not** install PyTorch, TensorFlow, Hugging Face models, Sentence Transformers, ChromaDB, FAISS, LangChain, LangGraph, MLflow, Evidently, PostgreSQL, Redis, Celery, or local model weights. The application uses:

- SQLite for persistent workspace data (one local database file).
- NumPy/Pandas for deterministic finance analytics and small statistical forecasts.
- Organization-scoped BM25-style lexical retrieval, with optional semantic vector search and hybrid ranking when the advanced stack is installed.
- Optional Groq or OpenAI-compatible hosted LLM synthesis; no provider key is required for deterministic analytics.
- React + Vite with no charting/UI library; the dashboard visualizations are CSS-based.

Runtime dependencies are installed only when you run the setup script. The normal local and Docker setup remains lightweight. The separate advanced install adds heavyweight AI/ML packages; pretrained weights download only when a model is first used. Container mode builds only two application services (API and frontend) and persists SQLite in `backend/data`.

## Roles and access control

| Capability | Administrator | Workspace member |
|---|:---:|:---:|
| Overview, financial summary, variance and anomaly monitoring | Yes | Yes |
| Import/replace the shared workspace financial dataset | Yes | Yes |
| Forecasting, ML Studio and scenario analysis | Yes | Yes |
| Document upload, search and AI copilot | Yes | Yes |
| Excel report export | Yes | Yes |
| Create/manage users and view the audit trail | Yes | No |

All signed-in users have the same product-feature access; administrator role is reserved for account management and audit controls. Dataset imports replace shared workspace data for all members. These permissions are enforced by FastAPI on the server; hiding a menu item is not the security control. Financial records, documents and audit events are scoped to an organization ID. The initial installation creates one default workspace. Multi-organization provisioning and external identity-provider/SSO integration are future extensions.

## Windows 10/11 local setup (recommended)

Prerequisites: Python **3.12 x64**, Node.js **20.19+ or 22.12+**, npm, and PowerShell. The setup script creates a project `.env` with a unique JWT secret, creates `backend/.venv`, installs the lightweight Python requirements and runs `npm ci` from the committed `frontend/package-lock.json`. It does not install any local AI models.

```powershell
# Run from the extracted FinSight-AI-Enterprise-Advanced-AI-ML-3.1.0 folder
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-local.ps1
```

After setup, open **PowerShell terminal 1**:

```powershell
Set-Location .\backend
.\.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload --port 8000
```

Open **PowerShell terminal 2**:

```powershell
Set-Location .\frontend
npm run dev
```

Open <http://localhost:5173>. On first local launch, create the first administrator account; the setup key is optional in development. In production/Docker mode, copy `BOOTSTRAP_SECRET` from the private project `.env` into the Workspace setup key field. Production refuses to bootstrap without it. Bootstrap closes automatically after the first admin is created. Use a password with at least 12 characters, upper/lower-case letters, a number and a symbol.

API documentation: <http://localhost:8000/docs>
Health check: <http://localhost:8000/health>

### Optional hosted AI

AI-assisted writing is optional. The financial calculations, forecast and RAG lexical retrieval work without a provider key. To enable hosted synthesis, edit the project-root `.env`:

```dotenv
LLM_PROVIDER=groq
GROQ_API_KEY=your_real_key
LLM_MODEL=openai/gpt-oss-120b
```

Or select `openai` and configure `OPENAI_API_KEY`; the default is `gpt-6-luna`. You may override either provider model with `LLM_MODEL`. Do not commit `.env`. When a hosted provider is enabled, the question, deterministic analytics payload and retrieved document excerpts are sent to that provider. Review your organization's data-sharing policy before enabling it.


## Password authentication and account recovery

Sign in with a username or email address and password; no external email service or verification code is used. After the first administrator bootstraps the workspace, anyone can register an ordinary user account and sign in immediately. Registration asks for a username or email address, password and password confirmation. Administrators are not involved in activating ordinary registrations.

The login screen's password-help action always gives the same instructions and does not reveal whether an account exists. Users must contact their workspace administrator and verify their identity out of band. An authenticated administrator can issue a random, one-time recovery credential for an active workspace user. The credential is displayed once to the administrator for secure handoff, stored only as an HMAC hash, expires after 15 minutes, and allows at most five failed identity checks. The user must enter it with their username/email and a new password. Successful recovery revokes previous sessions.

The workspace has exactly one protected active super administrator. Administrators cannot promote users or recover their own account through the API. If the existing super administrator is locked out, use the local SQLite recovery procedure in [docs/OPERATIONS.md](docs/OPERATIONS.md). The utility lists existing admins without password hashes, asks you to select and confirm the existing account, and lets you change its login identifier and password without echoing the password. It preserves the same user ID, workspace and role, revokes existing sessions, and writes an audit event. Do not recreate the database or delete users to recover access.

The existing unique `users.email` database column stores each normalized login identifier, which may be an email address or username. This avoids a user-table rebuild and preserves existing email accounts. FinSight does not verify addresses or send email. Existing legacy authentication schema is left untouched by the additive database updates and is no longer used.

## Advanced AI/ML stack (optional)

The project contains working modules for: PyTorch and TensorFlow financial sequence transformers; Hugging Face Transformers/FinBERT; Sentence Transformers embeddings; persistent ChromaDB and FAISS vector stores; hybrid lexical + semantic RAG with reciprocal-rank fusion and optional CrossEncoder reranking; LangChain retrieval integration; LangGraph intent/research/finance/response agents; MLflow experiment tracking and best-effort model registry; PSI/Evidently drift monitoring; APScheduler interval retraining; and CUDA detection with CPU fallback.

Install the standard project first, then run this from the project root in PowerShell:

```powershell
.\scripts\install-advanced-ml.ps1
```

This installs the optional packages listed in `backend/requirements-ml.txt` into `backend/.venv`. It is a large install and is separate from the normal setup. The first embedding or FinBERT request may download model weights. PyTorch uses CUDA only when its installed wheel and NVIDIA driver expose a working CUDA runtime; it retries training on CPU if CUDA execution fails. TensorFlow on native Windows uses CPU; use a supported Linux/WSL2 environment for TensorFlow GPU workloads.

The **AI Operations** page shows runtime package availability and provides model training, active-model inference, drift scanning, FinBERT sentiment, retraining controls and experiment history. Advanced APIs require a signed-in workspace account; package-backed capabilities still depend on the optional AI/ML dependencies. Key endpoints: `GET /api/ml/advanced/status`, `POST /api/ml/advanced/train`, `GET /api/ml/advanced/forecast`, `GET /api/ml/advanced/runs`, `POST /api/ml/advanced/drift`, `POST /api/ml/advanced/sentiment`, and `GET/POST /api/ml/advanced/retraining`.

Scheduled retraining is disabled by default. To enable it, add `AUTO_RETRAIN_ENABLED=true` and `RETRAIN_INTERVAL_HOURS=24` to the private project `.env`, configure `RETRAIN_METRIC` and `RETRAIN_PERIODS` if needed, and restart the backend. Use exactly one scheduler process. Models are promoted only when a neural candidate passes the chronological holdout gate against the naïve last-value baseline and improves on the active model for the same workspace and metric.

The bundled demo includes only a few quarterly periods. This is not enough evidence for a reliable neural forecast; use several years of monthly/weekly history and independent backtesting. Forecasts are planning estimates, not guarantees or investment advice.

## Docker Compose (optional)

Docker Desktop must be healthy before running these commands. Use the setup script once to generate `.env`, including a strong one-time `BOOTSTRAP_SECRET`, then:

```powershell
docker compose config
docker compose up --build -d
docker compose ps
```

Open <http://localhost:3000>. Compose starts only the backend and frontend. SQLite is persisted in `backend/data/finsight.db`; uploads/documents are stored in the database, not as a separate vector database. No `docker compose down -v`, volume prune or factory reset is required for normal use. To stop without deleting data:

```powershell
docker compose down
```

For a consistent PowerShell backup of SQLite and uploads, follow [docs/OPERATIONS.md#backup](docs/OPERATIONS.md#backup).

To inspect service logs:

```powershell
docker compose logs --tail 150 backend
docker compose logs --tail 150 frontend
```

For an actual production deployment, use a managed PostgreSQL database, HTTPS reverse proxy, external secret manager, backups and a migration process. The included Compose file is a compact single-host/demo deployment, not a high-availability architecture.

## Financial data format

CSV/XLSX imports require these case-insensitive columns:

`department, category, period, budget, actual`

Optional columns: `revenue`, `currency`. Numeric amounts must be finite and non-negative. Imports are limited to 15 MB and 100,000 rows. Importing a new dataset replaces the current dataset for the workspace and is restricted to administrators. Try `backend/data/demo_financials.csv` first.

## API overview

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `/health` | Public | API/database health |
| GET | `/api/auth/bootstrap-status` | Public | First-admin setup state |
| POST | `/api/auth/bootstrap` | Public, one-time | Create first administrator |
| POST | `/api/auth/login` | Public, rate-limited | Sign in with password |
| GET | `/api/auth/me` | Signed-in | Current account and entitlements |
| POST | `/api/auth/password` | Signed-in | Change password and revoke sessions |
| POST | `/api/auth/register` | Public, rate-limited | Create an active ordinary user account |
| POST | `/api/auth/password/forgot` | Public, rate-limited | Return generic administrator-assisted recovery instructions |
| POST | `/api/auth/password/recover` | Public, rate-limited | Set a new password using an administrator-issued credential |
| POST | `/api/auth/logout` | Signed-in | Revoke current server-side session |
| GET | `/api/dashboard` | Signed-in | Workspace summary and exceptions |
| GET | `/api/financials/summary` | Signed-in | Financial KPIs |
| GET | `/api/financials/variance` | Signed-in | Department variance |
| GET | `/api/financials/anomalies` | Signed-in | Rule-based flags |
| POST | `/api/financials/import` | Signed-in | Replace shared workspace dataset |
| GET | `/api/forecast` | Signed-in | Lightweight trend forecast and indicative range |
| POST | `/api/ml/forecast/run` | Signed-in | Train, chronologically backtest and persist a model run |
| GET | `/api/ml/runs` | Signed-in | Recent workspace model-run history |
| GET | `/api/ml/anomalies` | Signed-in | Robust MAD outlier scan |
| GET | `/api/ml/advanced/status` | Signed-in | Optional package and CUDA/CPU capability status |
| POST | `/api/ml/advanced/train` | Signed-in | Train and evaluate a PyTorch/TensorFlow transformer or baseline |
| GET | `/api/ml/advanced/forecast` | Signed-in | Inference from the promoted model for the selected metric |
| GET | `/api/ml/advanced/runs` | Signed-in | Advanced experiment history and promotion state |
| POST | `/api/ml/advanced/drift` | Signed-in | Period-level PSI and optional Evidently report |
| POST | `/api/ml/advanced/sentiment` | Signed-in | Hugging Face FinBERT sentiment |
| GET | `/api/ml/advanced/retraining` | Signed-in | Retraining scheduler status |
| POST | `/api/ml/advanced/retraining/run` | Signed-in | Trigger immediate retraining |
| POST | `/api/scenario` | Signed-in | What-if scenario |
| POST | `/api/documents/upload` | Signed-in | Index PDF/TXT/MD document |
| GET | `/api/documents` | Signed-in | List workspace documents |
| GET | `/api/documents/search` | Signed-in | Hybrid lexical + optional semantic vector search |
| POST | `/api/chat` | Signed-in | Financial copilot with optional hosted LLM |
| GET | `/api/reports/excel` | Signed-in | Download Excel report |
| GET | `/api/admin/users` | Admin | List users |
| POST | `/api/admin/users` | Admin | Create a workspace member |
| PATCH | `/api/admin/users/{id}` | Admin | Activate or deactivate a user |
| POST | `/api/admin/users/{id}/password-recovery` | Admin | Issue a one-time user recovery credential |
| GET | `/api/admin/audit` | Admin | Recent administrative activity |
| GET | `/api/admin/overview` | Admin | Workspace counts |

## Tests

From the project root:

```powershell
Set-Location .\backend
python -m pip install -r requirements-test.txt
python -m pytest -q
```

Frontend production build:

```powershell
Set-Location .\frontend
npm install --no-audit --no-fund
npm run build
```

GitHub Actions runs backend tests, the frontend production build and Docker image builds. It publishes images to GHCR only for pushes to `main`/`master` and version tags, not for pull requests. CI success is required before image publication.

## Security notes and limits

- Passwords are hashed with Argon2; no password is stored in plaintext.
- JWT tokens are signed with a per-installation secret and each token has a server-side session record. Logout, password changes and account deactivation revoke sessions. Local setup generates a unique JWT secret and one-time bootstrap key. Production must provide a strong `JWT_SECRET` (at least 48 characters) and `BOOTSTRAP_SECRET` (at least 32 characters); the setup key is required only while creating the first administrator.
- The first administrator bootstrap is one-time; production bootstrap additionally requires the private `BOOTSTRAP_SECRET`. Public self-registration is limited to ordinary users; administrator provisioning requires an authenticated administrator.
- Administrator-role and active-account checks are performed server-side. All authenticated workspace members can use product features. User-management requests cannot assign or change roles; a partial unique index prevents more than one active administrator per workspace.
- Public registration is available after the first administrator bootstraps the workspace. New accounts are immediately active and always receive the ordinary-user role. Public password-help responses do not disclose account existence.
- User recovery credentials are cryptographically random, HMAC-hashed with the installation secret, short-lived, single-use, attempt-limited, and excluded from logs. Recovery revokes all prior sessions. The super administrator can only be recovered locally with the SQLite CLI.
- User records, documents and audit log entries are filtered by workspace organization ID.
- The login endpoint has a small in-memory IP throttle. Put a reverse proxy/WAF with durable rate limiting in front of any public deployment.
- CORS is allow-listed; do not add `*` with credentials.
- Hosted AI is opt-in and sends prompt context to the configured provider.
- The app is an analytics/portfolio workspace, not a regulated accounting ledger, financial control system, investment adviser or substitute for independent review. Forecast outputs are estimates.

Before public production use, add Alembic migrations, managed database backups, HTTPS, SSO/MFA, secrets management, durable rate limiting, object storage, tenant provisioning controls, retention policy and an independent security review. Do not expose this local SQLite deployment directly to the public internet.

## Project layout

```text
FinSight-AI-Enterprise-Advanced-AI-ML-3.1.0/
├── backend/app/       FastAPI, models, authentication, analytics, advanced AI/ML
├── backend/data/      Demo CSV and local SQLite database (generated at runtime)
├── backend/tests/     API, authorization and analytics tests
├── frontend/src/      React dashboard and admin console
├── scripts/           Windows setup, advanced ML install and package verification
├── database/          SQL reference schema
├── docs/              Architecture, security and operations guides
├── .github/workflows/ CI/CD and dependency checks
├── compose.yaml       Small 2-service Docker deployment
└── .env.example       Safe environment template (no real secrets)
```
