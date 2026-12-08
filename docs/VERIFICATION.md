# Build and verification report — FinSight AI Enterprise 3.1.0

This report describes checks run against the 3.1.0 project tree built from the uploaded `FinSight-AI-main` ZIP. It does not claim that optional external packages, downloaded model weights, GPU drivers, Docker images or a production deployment were exercised when they were not available in the build environment.

## Passed checks

| Check | Result |
|---|---|
| Python bytecode compilation (`python -m compileall -q app`) | Passed |
| Backend suite (`python -m pytest -q`) | 54 passed |
| Backend coverage gate (`--cov-fail-under=70`) | Passed; 81.91% on this runner with the project coverage configuration |
| CPU PyTorch Transformer training and saved-artifact inference | Passed with the runner's preinstalled CPU-only PyTorch 2.10.0 |
| Chronological period sorting and promotion lifecycle | Passed; includes activation failure preserving the previous promoted model |
| Scheduler isolation test | Passed; one workspace failure does not block later workspaces |
| Runtime capability report, authorization and advanced API tests | Passed |
| JavaScript/JSX syntax parse and transpilation | Passed for both frontend source files using the globally installed TypeScript parser |
| CSS structural brace check and finance image references | Passed |
| `package.json` / `package-lock.json` root and direct dependency versions | Passed |
| Compose and GitHub Actions YAML parsing | Passed |
| Source checksum manifest on extracted release archive | Passed on the extracted release ZIP using `python scripts/verify-package.py` |

The base CI environment intentionally does not install the heavyweight optional AI stack. `backend/.coveragerc` therefore measures the core application and excludes the model/vector/agent adapter modules that require optional integrations. The runner-specific PyTorch test is still executed when PyTorch is present and is skipped by default CI when it is absent.

## Not verified in this environment

- **Frontend production bundle:** `npm ci` did not finish because requests to the npm registry timed out. The source was parsed/transpiled and the lockfile was checked, but `npm run build` was not completed.
- **Optional package-backed integrations:** TensorFlow, Hugging Face Transformers, Sentence Transformers, ChromaDB, FAISS, LangChain, LangGraph, MLflow, Evidently and APScheduler were not installed in this environment. Their install script, adapters and fallback behaviour are included, but those package-specific integration paths still need a smoke test after `scripts/install-advanced-ml.ps1` completes on the target machine.
- **Pinned PyTorch version and GPU:** the available local CPU smoke test used the runner's preinstalled PyTorch 2.10.0+cpu, not the project optional requirement lower bound. No CUDA device was available. The project detects CUDA and retries PyTorch training on CPU if CUDA execution fails, but a real NVIDIA/CUDA run was not performed.
- **Model downloads:** FinBERT, the finance embedding model and CrossEncoder weights were not downloaded or executed. Their first use requires network access and may require additional storage.
- **Docker and browser E2E:** Docker Engine and a browser automation runtime were unavailable. Compose YAML was parsed; container builds and browser-driven workflows were not executed.
- **Security audit:** npm registry timeouts prevented `npm audit`; `pip-audit` was not run against the optional ML requirements in this workspace.

## Runtime and promotion safety

The regular local setup installs only the lightweight backend requirements. Run `scripts/install-advanced-ml.ps1` separately to install the advanced stack in `backend/.venv`. Model weights remain lazy downloads. Scheduled retraining is off by default and intended for one API scheduler process. Drift comparison requires at least six distinct reporting periods. A neural candidate is promoted only when its chronological holdout MAE beats the naïve last-observation baseline and improves on the currently promoted run for the same workspace and metric. If filesystem activation fails, the candidate is rejected and the previous active model remains promoted.

The standard Docker image intentionally remains small and does not install the advanced ML stack. The native Windows TensorFlow backend is CPU-oriented; PyTorch CUDA depends on a compatible CUDA-enabled PyTorch wheel and NVIDIA driver. Review third-party model-weight licenses before commercial use, especially the default FinBERT model card.

## Source provenance and archive safety

The latest uploaded `FinSight-AI-main` ZIP was selected as the source baseline. Three older `FinSight-AI-Enterprise-3.0-Pro-Verified` archives were duplicate variants and were not used as replacement source. The uploaded premium finance UI package contained the same stylesheet and two finance image assets already present in the newer baseline; those assets remain included.

The four checksum mismatches found in the original source manifest were repaired by regenerating the manifest for this release. The final archive excludes private `.env` files, local database files, uploaded documents, trained model weights, vector indexes, MLflow stores, virtual environments, `node_modules`, generated frontend builds, logs, bytecode and test caches.
