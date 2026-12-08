-- Advanced ML experiment records. Runtime development databases are created
-- through SQLAlchemy metadata; production upgrades should run migrations first.
CREATE TABLE advanced_ml_runs (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    metric VARCHAR(40) NOT NULL,
    backend VARCHAR(40) NOT NULL,
    algorithm VARCHAR(100) NOT NULL,
    device VARCHAR(40) NOT NULL,
    evaluation_json TEXT NOT NULL,
    forecast_json TEXT NOT NULL,
    feature_metadata_json TEXT NOT NULL,
    artifact_path TEXT,
    tracking_json TEXT NOT NULL,
    promoted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX ix_advanced_ml_runs_org_created ON advanced_ml_runs(organization_id, created_at);
