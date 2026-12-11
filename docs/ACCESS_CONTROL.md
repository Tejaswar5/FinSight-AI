# Access control model

## Identity lifecycle

1. A fresh workspace has no users.
2. `/api/auth/bootstrap-status` reports that bootstrap is required.
3. `/api/auth/bootstrap` creates exactly one first account with `role=admin`. In production, the request must include the one-time `BOOTSTRAP_SECRET` configured in the private `.env`; the application refuses to start in production if that secret is missing or shorter than 32 characters.
4. Once any account exists in the default workspace, bootstrap returns HTTP 409.
5. Administrators provision additional accounts through `/api/admin/users`.
6. Login returns a signed JWT containing a unique `jti`. A corresponding server-side `auth_sessions` row is checked on every authenticated request. Logout, password changes and account deactivation revoke active sessions. User role and active state are resolved from the database on every request rather than trusted from token claims.

## Product and administrator access

- Every active, authenticated workspace member can use product features: dashboards, data import, forecasting, ML, scenarios, documents, copilot and reports.
- `role=admin` additionally permits account management and access to the administrative audit trail.
- Plan fields are not accepted by user-management APIs and do not control feature access. The legacy SQLite `plan` column is retained only for compatibility with existing databases.

Dataset imports replace the shared financial dataset for the whole workspace. Administrators remain responsible for user provisioning and audit controls.

## Account recovery

- Password recovery always returns the same start message for eligible and unknown addresses. A recovery code is sent to the verified recovery email when one exists, otherwise to the registered sign-in email.
- Forgot-email recovery only works through a recovery email that was previously verified while signed in. The sign-in email stays masked until the one-time reveal proof is redeemed.
- Recovery codes are six digits, expire after five minutes, allow at most five attempts, and use the same 60-second resend cooldown as other email OTPs.
- Changing a recovery email requires the current password and verification of the new address. The update is not active until the code is verified; the sign-in and previous recovery addresses receive security notices when delivery is available.
- Password reset revokes every active server-side session and records a password-reset audit event. Recovery proofs are short-lived, single-use, and stored as hashes.
- On startup, the API adds nullable recovery-email fields to legacy `users` tables and creates the recovery-proof table. The migration is additive and leaves existing accounts and records intact.

## Workspace boundaries

`FinancialRecord`, `Document`, and `AuditLog` have an `organization_id`. Every query in API handlers filters by the authenticated user's organization. The initial app has one default workspace. Organization creation, membership invitations and cross-workspace administration are not yet exposed in the UI.

## Audit trail

Admin provisioning, role/status changes, dataset imports, document ingestion, report exports and password changes are recorded in `audit_logs`. Passwords, tokens and provider keys are never written into audit details.
