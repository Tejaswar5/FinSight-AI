-- Reference schema for administrators reviewing the SQLite/SQLAlchemy models.
-- Runtime development databases are created from backend/app/models.py.
CREATE TABLE organizations (
    id INTEGER PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    slug VARCHAR(80) NOT NULL UNIQUE,
    created_at TIMESTAMP NOT NULL
);
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email VARCHAR(320) NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('admin','user')),
    plan VARCHAR(20) NOT NULL CHECK (plan IN ('standard','premium')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL,
    last_login_at TIMESTAMP,
    UNIQUE (organization_id, email)
);
CREATE TABLE financial_records (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    department VARCHAR(160) NOT NULL,
    category VARCHAR(160) NOT NULL,
    period VARCHAR(80) NOT NULL,
    budget FLOAT NOT NULL DEFAULT 0,
    actual FLOAT NOT NULL DEFAULT 0,
    revenue FLOAT,
    currency VARCHAR(3) NOT NULL DEFAULT 'INR',
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX ix_records_org_period ON financial_records(organization_id, period);
CREATE TABLE documents (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    uploaded_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    filename VARCHAR(255) NOT NULL,
    content_type VARCHAR(120) NOT NULL,
    text_content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL,
    UNIQUE (organization_id, filename)
);
CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action VARCHAR(100) NOT NULL,
    target_type VARCHAR(80) NOT NULL,
    target_id VARCHAR(80),
    detail TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL
);

CREATE TABLE auth_sessions (
    id VARCHAR(64) PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX ix_auth_sessions_user_id ON auth_sessions(user_id);

CREATE TABLE ml_runs (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    task_type VARCHAR(40) NOT NULL,
    metric VARCHAR(40) NOT NULL,
    algorithm VARCHAR(80) NOT NULL,
    training_points INTEGER NOT NULL,
    validation_points INTEGER NOT NULL,
    metrics_json TEXT NOT NULL,
    forecast_json TEXT NOT NULL,
    feature_metadata_json TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX ix_ml_runs_org_created ON ml_runs(organization_id, created_at);
