# Access control and entitlement model

## Identity lifecycle

1. A fresh workspace has no users.
2. `/api/auth/bootstrap-status` reports that bootstrap is required.
3. `/api/auth/bootstrap` creates exactly one first account with `role=admin`. In production, the request must include the one-time `BOOTSTRAP_SECRET` configured in the private `.env`; the application refuses to start in production if that secret is missing or shorter than 32 characters.
4. Once any account exists in the default workspace, bootstrap returns HTTP 409.
5. Administrators provision additional accounts through `/api/admin/users`.
6. Login returns a signed JWT containing a unique `jti`. A corresponding server-side `auth_sessions` row is checked on every authenticated request. Logout, password changes and account deactivation revoke active sessions. User role, plan and active state are resolved from the database on every request rather than trusted from token claims.

## Role and plan

- `role=admin`: administration and all premium capabilities.
- `role=user, plan=standard`: dashboard, summary, variance and anomaly endpoints.
- `role=user, plan=premium`: standard capabilities plus forecasting, scenarios, document ingestion/search, copilot and report export.

An administrator may assign `plan=premium` through `PATCH /api/admin/users/{id}`. The UI presents the same permissions, but server-side dependencies are authoritative.

## Workspace boundaries

`FinancialRecord`, `Document`, and `AuditLog` have an `organization_id`. Every query in API handlers filters by the authenticated user's organization. The initial app has one default workspace. Organization creation, membership invitations and cross-workspace administration are not yet exposed in the UI.

## Audit trail

Admin provisioning, plan/role/status changes, dataset imports, document ingestion, report exports and password changes are recorded in `audit_logs`. Passwords, tokens and provider keys are never written into audit details.
