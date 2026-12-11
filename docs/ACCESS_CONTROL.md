# Access control model

## Identity lifecycle

1. A fresh workspace has no users. `/api/auth/bootstrap-status` reports that setup is required.
2. `/api/auth/bootstrap` creates the first and only super administrator. In production, the request must include the one-time `BOOTSTRAP_SECRET` configured in the private `.env`; production refuses to start if that secret is missing or shorter than 32 characters.
3. After the first administrator has bootstrapped the workspace, public registration creates an active ordinary `user` immediately. Registration accepts a username or email address; identifiers are normalized to lowercase and stored in the existing unique `users.email` column to avoid a table rebuild. Existing email addresses remain valid identifiers.
4. Login checks the username/email and password. A session is issued only for an active account. Each JWT `jti` is backed by an `auth_sessions` row that is checked on every authenticated request. Logout, password changes, recovery, and account deactivation revoke sessions.

## Product and administrator access

- Every active, authenticated workspace member can use product features: dashboards, data import, forecasting, ML, scenarios, documents, copilot and reports.
- The existing `role=admin` identifies the sole super administrator and permits account provisioning and audit access.
- User creation schemas do not accept a role, and update schemas allow only activation changes. Ordinary users cannot promote themselves; administrators cannot create or promote another administrator. A SQLite partial unique index enforces at most one active administrator per workspace, while the API prevents deactivation of the last active super administrator.
- Plan fields are not accepted by user-management APIs and do not control feature access. The legacy SQLite `plan` column is retained for compatibility.

Dataset imports replace the shared financial dataset for the whole workspace.

## Account recovery

- The public password-help endpoint is rate-limited and always returns the same administrator-contact instructions without checking account existence.
- Users must contact the workspace administrator and verify their identity out of band. Only the authenticated super administrator can issue a recovery credential, and only for an active ordinary user. The credential is cryptographically random, returned once to the administrator for out-of-band handoff, stored only as an HMAC-SHA256 digest keyed with the installation secret, and expires after 15 minutes.
- Issuing a credential invalidates any earlier unused credential for that user. The administrator can issue no more than three for a user in 15 minutes; requests are also rate-limited per administrator and IP. Credential/email mismatches are limited to five attempts, and public completion attempts are rate-limited by IP.
- The user must submit the credential with their username/email and a new password. Success consumes the credential, updates the password hash, revokes every existing session, issues a fresh session, and records an audit event without the credential or password.
- The super administrator cannot be recovered through a public or administrator API. Use the local SQLite-only `python -m app.recover_super_admin` procedure documented in [OPERATIONS.md](OPERATIONS.md). It lists existing administrator IDs without password hashes, requires selection and typed confirmation, prompts for a new identifier and password without echoing the password, updates that same account, and revokes its sessions.
- The legacy `users.email` column stores the normalized login identifier, which may be an email address or username. The application does not send or verify email. Legacy authentication schema is not dropped; the application no longer uses it.

## Workspace boundaries

`FinancialRecord`, `Document`, and `AuditLog` have an `organization_id`. Every API query filters by the authenticated user's organization. The initial application has one default workspace; organization creation, invitations, and cross-workspace administration are not exposed in the UI.

## Audit trail

Admin provisioning, account status changes, recovery issuance/completion, local super administrator recovery, dataset imports, document ingestion, report exports, and password changes are recorded in `audit_logs`. Passwords, recovery credentials, tokens, and provider keys are never written into audit details.
