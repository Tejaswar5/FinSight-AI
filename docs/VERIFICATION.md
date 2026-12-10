# Build and verification report — FinSight AI Enterprise 3.1.0

Verification performed on 2026-12-10 against the supplied checkout on `feature/gmail-email-otp-auth`. Local test/build results cover the maintenance changes in this checkout; GitHub results below refer only to remote commits identified in the CI section.

## Passed checks

| Check | Result |
|---|---|
| Python compilation | Passed with Python 3.12.10 (`compileall`) |
| Backend tests and coverage | **69 passed**, 83.71% coverage; 70% CI threshold met |
| Frontend production build | Passed with Vite 8.4.1 |
| Frontend dependency audit | `npm audit --audit-level=high`: 0 vulnerabilities |
| Compose configuration | `docker compose config --quiet`: passed |
| Docker image builds | Backend and frontend images built successfully |
| Running services | Backend and frontend healthy after recreation |
| Backend and SQLite health | `GET /health`: HTTP 200, database `ok` |
| Frontend/reverse proxy | `/health` and `/api/auth/bootstrap-status`: HTTP 200 |
| Browser smoke check | OTP login UI served; no browser console errors; no horizontal overflow at 1280, 768 or 390 px |
| Persistent paths | `backend/data/finsight.db` and `backend/uploads` remained present through container recreation |
| Workspace persistence | First-administrator bootstrap remained complete after container recreation |
| Recent backend logs | No credential/debug markers or error/traceback lines in the inspected tail |

The backend run emitted 13 non-failing warnings from optional Evidently/Litestar/SciPy dependencies.

## Feature evidence and limits

- Authentication lifecycle, role/premium authorization, session revocation, OTP expiry, attempt limits, resend invalidation and SMTP failure behavior are tested with isolated SQLite and mocked SMTP. No credentials or real OTPs are used in automated tests.
- Financial dashboard totals, replacement imports, CSV/XLSX validation, size and empty-file handling, scenario calculations, chronological forecasting/backtesting and workbook sheet/totals are covered by tests. Negative revenue validation and period ordering were fixed with regression tests.
- Financial record and document search organization scoping are tested. TXT document ingestion/lexical retrieval and deterministic copilot responses are tested; real PDF/Markdown upload and optional semantic model retrieval were not manually exercised.
- Hosted LLM provider selection is covered with mocks. No live Groq/OpenAI request was made.
- PyTorch 2.15.0+cpu training and saved-artifact inference passed in the Python 3.12 test environment. CUDA was unavailable. The test data is a small synthetic series and does not establish forecasting reliability.
- PSI/drift, promotion safety, scheduler job isolation and MLflow fallback behavior have automated coverage. In the running Compose backend, all optional ML packages (PyTorch, TensorFlow, Transformers, Sentence Transformers, ChromaDB, FAISS, LangChain, LangGraph, MLflow, Evidently and APScheduler) are absent; advanced package-backed paths and model downloads are therefore not active there. Scheduled retraining is disabled.

## Gmail OTP integration status

The backend container loaded SMTP host `smtp.gmail.com`, port `587`, configured user and sender matched, and the configured password length was 16 characters. Length alone cannot establish that the value is a valid Google App Password.

One non-debug protocol diagnostic returned EHLO `250`, STARTTLS `220`, post-TLS EHLO `250`, and advertised AUTH mechanisms `LOGIN`, `PLAIN`, `XOAUTH2`, `PLAIN-CLIENTTOKEN`, `OAUTHBEARER` and `XOAUTH`. The server closed the connection during AUTH without returning an SMTP rejection code. The application code was not changed because diagnostics did not demonstrate an SMTP sequence defect. **Authentication and real mailbox delivery remain unverified.** No real email, registration OTP or OTP login was completed.

The account owner must verify the active Google App Password/account policy in Google Account settings and update the private local `.env` only if needed; do not share the value. Then restart the backend and test delivery to an accessible mailbox. SMTP protocol debug logging remains disabled.

## CI and pull request

GitHub Actions run `48294570926` completed successfully for remote head `f0dced0`: backend tests/security checks and frontend build/audit passed; Docker publish was skipped for the pull-request event. This does **not** validate the uncommitted local maintenance changes.

The latest `main` push workflow (`48274835821`, commit `916b4d2`) passed backend tests/security and the frontend build/audit, but its Docker image job failed while pushing `ghcr.io/tejaswar5/finsight-frontend` with `permission_denied: write_package`. The workflow already grants `packages: write`; the package's GitHub Actions access must authorize this repository before main-branch publishing can succeed. Local Docker image builds passed, but that does not verify registry publishing.

Pull request [Tejaswar5/FinSight-AI#13](https://github.com/Tejaswar5/FinSight-AI/pull/13) was open and in draft when inspected; the supplied checkout's `origin` points to that repository and its branch matched the PR head. No merge or change to `main` was performed.

## Security and production readiness

No confirmed exploitable vulnerability was identified in the focused source review. Passwords use Argon2; JWTs are checked against server-side sessions; OTPs are short-lived, single-use keyed hashes; API authorization and organization-scoped data queries are server-side; uploads have extension/size/path checks; SQLAlchemy uses parameterized queries; CORS is allow-listed; report strings are escaped for Excel formulas. `.env` remains ignored and was not read or printed.

The in-memory login throttle is not durable across workers and sees the reverse-proxy connection address in this Compose topology. The present SQLite, single-host Compose setup is for local/demo use, not public/high-availability production. Production work remains: Alembic migrations, managed PostgreSQL, automated encrypted backups and restore testing, HTTPS/production proxy, external secret management, durable rate limiting, monitoring/alerting, retention policy, tenant provisioning, SSO/additional MFA, independent security review, and deployment/rollback procedures.

The local/demo release is **not acceptance-complete** until Gmail AUTH and real OTP delivery succeed. Public production deployment is not ready. See [OPERATIONS.md](OPERATIONS.md) for safe local backup and operating instructions.
