# Verification report

## Current authentication change set

| Check | Result |
|---|---|
| Full backend suite | **78 passed, 1 skipped** on Python 3.12 using isolated test dependencies |
| Focused authentication and recovery tests | **31 passed** |
| Frontend production build | Passed with Vite 8.4.1 |
| Docker Compose configuration | `docker compose config --quiet`: passed |
| Python syntax checks | Pylance found no syntax errors in the changed backend source and test files |
| Recovery function call sites | Pylance reports all three call sites compatible |
| Authentication integration | Immediate registration activation, username/email normalization and login, authorization boundaries, password recovery, account preservation, session revocation and no-SMTP behavior are covered by tests |
| Recovery CLI | Tests verify identifier/password recovery in place, existing admin ID/workspace/role preservation, inactive-admin preservation, hash-free listing, and typed confirmation |

Pytest emitted one non-failing Starlette deprecation warning about its `httpx` test client integration. One existing optional-dependency test was skipped.

## Scope and limitations

- Tests use isolated in-memory SQLite. The installed application database, user records, financial data, uploads, Docker volumes, and running services were not accessed or modified. `.env` was not modified or disclosed.
- No new user-table schema migration was added: username identifiers reuse the existing unique `users.email` column. The existing additive recovery-table and one-active-admin index migrations were not run against the live database.
- Docker Compose was parsed only. Docker images were not rebuilt, services were not restarted, and no browser-driven end-to-end session was performed.
- A production deployment was not attempted or approved. Public production use still requires durable rate limiting, HTTPS/proxy configuration, managed backups and restore testing, and independent security review.

## Security behavior covered

- After workspace bootstrap, public registration creates an active ordinary user immediately. Registration cannot set a role, and email and username identifiers are normalized. The login endpoint accepts the new `identifier` field and remains compatible with existing email-based request payloads.
- User-management APIs reject role assignment. Ordinary users cannot access administrator endpoints; administrators cannot create or promote another administrator, and the final active administrator cannot be deactivated.
- User recovery credentials are generated randomly, stored as keyed HMAC digests, expire after 15 minutes, are single-use, invalidate the previous unused credential, and enforce failed-attempt and request limits. Completion requires a new password and revokes existing sessions.
- The local super-administrator utility has no public endpoint, lists IDs and login identifiers without password hashes, requires explicit typed confirmation, changes credentials on the existing user record, preserves its workspace/role/ID, revokes prior sessions, and writes a credential-free audit event.
- No authentication route or configuration requires SMTP, an email provider, or OTP delivery. The live database and its records were not modified.

See [ACCESS_CONTROL.md](ACCESS_CONTROL.md) and [OPERATIONS.md](OPERATIONS.md) for authentication and recovery procedures.
