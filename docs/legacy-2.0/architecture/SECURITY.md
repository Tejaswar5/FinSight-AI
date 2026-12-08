# Security

Implemented: extension allowlist, 15 MiB upload limit, basename normalization, empty-file rejection, Pydantic question bounds, parameterized SQL is expected for any future ORM integration, CORS allowlist for local frontend origins, environment-based API keys, and no secrets committed in `.env.example`.

Not implemented: JWT access/refresh lifecycle, password hashing, RBAC enforcement, tenant authorization, API rate limiting, CSRF strategy, malware scanning, encrypted object storage, audit trail, secrets manager integration, and production TLS. Local Compose PostgreSQL credentials are development-only. Before production: rotate credentials, use managed secrets, restrict CORS, enforce authentication/authorization on every tenant resource, add audit logging and retention, scan uploads, isolate document indexes by tenant, and conduct security review.
