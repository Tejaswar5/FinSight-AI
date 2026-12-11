# Release notes

## Unreleased — FinSight AI Enterprise 3.1.0 maintenance

- Reject negative optional revenue values during financial dataset validation, consistent with the documented import rules.
- Aggregate period data chronologically before conventional forecasts and chronological holdout evaluation.
- Replace externally delivered authentication and recovery with local password flows.
- Enable immediate activation for public ordinary-user registration and username-or-email/password login.
- Add administrator-issued, one-time, HMAC-hashed user recovery credentials with expiry, attempt and rate limits, session revocation, and an audit trail that excludes the credential.
- Enforce one active super administrator per workspace with an additive SQLite index; refuse startup on pre-existing duplicate active admins without changing account data.
- Add a local SQLite CLI that lists and recovers the existing super administrator's identifier and password without creating or replacing accounts.
- Refresh the authentication experience with direct password sign-in, immediate account creation, administrator recovery instructions, a forced new-password recovery form, and responsive finance imagery.
- Exclude private environment files from backend and frontend Docker build contexts.
- Upgrade GitHub Actions references to Node 24-compatible major versions to address runner deprecation warnings.

The authentication changes are tested against isolated SQLite databases. The live application database is not migrated and production deployment is not attempted.
