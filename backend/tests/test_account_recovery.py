from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool

from conftest import auth, bootstrap, sign_in
from app import main
from app import recover_super_admin
from app.database import SessionLocal, migrate_super_admin_index
from app.models import AuditLog, PasswordRecoveryCredential, User
from app.recover_super_admin import (
    recover_super_admin_account,
)


def create_active_user(client, admin_token, email="member@example.com"):
    created = client.post(
        "/api/admin/users",
        headers=auth(admin_token),
        json={
            "email": email,
            "full_name": "Workspace Member",
            "password": "Workspace-Member-Password-123!",
        },
    )
    assert created.status_code == 201, created.text
    user_token, user = sign_in(
        client,
        email,
        "Workspace-Member-Password-123!",
    )
    return created.json()["id"], user_token, user


def issue_credential(client, admin_token, user_id):
    response = client.post(
        f"/api/admin/users/{user_id}/password-recovery",
        headers=auth(admin_token),
    )
    assert response.status_code == 201, response.text
    return response.json()["recovery_credential"]


def test_admin_recovery_is_hashed_single_use_and_revokes_sessions(client):
    admin_token, _ = bootstrap(client)
    user_id, old_token, user = create_active_user(client, admin_token)

    assert client.post(
        f"/api/admin/users/{user_id}/password-recovery"
    ).status_code == 401
    assert client.post(
        f"/api/admin/users/{user_id}/password-recovery",
        headers=auth(old_token),
    ).status_code == 403

    recovery_credential = issue_credential(client, admin_token, user_id)
    with SessionLocal() as db:
        stored = db.scalar(
            select(PasswordRecoveryCredential).where(
                PasswordRecoveryCredential.user_id == user_id
            )
        )
        assert stored is not None
        assert stored.credential_hash == main._recovery_credential_digest(
            recovery_credential
        )
        assert stored.credential_hash != recovery_credential
        assert len(stored.credential_hash) == 64
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "user.password_recovery_issued"
            )
        )
        assert audit is not None
        assert recovery_credential not in audit.detail

    completed = client.post(
        "/api/auth/password/recover",
        json={
            "email": user["email"],
            "recovery_credential": recovery_credential,
            "new_password": "Recovered-Password-123!",
        },
    )
    assert completed.status_code == 200, completed.text
    fresh_token = completed.json()["access_token"]
    assert client.get("/api/auth/me", headers=auth(fresh_token)).status_code == 200
    assert client.get("/api/auth/me", headers=auth(old_token)).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={
            "email": user["email"],
            "password": "Workspace-Member-Password-123!",
        },
    ).status_code == 401
    assert client.post(
        "/api/auth/password/recover",
        json={
            "email": user["email"],
            "recovery_credential": recovery_credential,
            "new_password": "Another-Recovered-Password-123!",
        },
    ).status_code == 400


def test_recovery_credentials_expire(client):
    admin_token, _ = bootstrap(client)
    user_id, _, user = create_active_user(client, admin_token)
    recovery_credential = issue_credential(client, admin_token, user_id)

    with SessionLocal() as db:
        stored = db.scalar(
            select(PasswordRecoveryCredential).where(
                PasswordRecoveryCredential.user_id == user_id
            )
        )
        stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    response = client.post(
        "/api/auth/password/recover",
        json={
            "email": user["email"],
            "recovery_credential": recovery_credential,
            "new_password": "Expired-Recovery-Password-123!",
        },
    )
    assert response.status_code == 400
    assert sign_in(
        client,
        user["email"],
        "Workspace-Member-Password-123!",
    )[1]["email"] == user["email"]


def test_recovery_credentials_allow_only_five_failed_identity_attempts(client):
    admin_token, _ = bootstrap(client)
    user_id, _, user = create_active_user(client, admin_token)
    recovery_credential = issue_credential(client, admin_token, user_id)

    for _ in range(5):
        response = client.post(
            "/api/auth/password/recover",
            json={
                "email": "wrong@example.com",
                "recovery_credential": recovery_credential,
                "new_password": "Failed-Recovery-Password-123!",
            },
        )
        assert response.status_code == 400

    with SessionLocal() as db:
        stored = db.scalar(
            select(PasswordRecoveryCredential).where(
                PasswordRecoveryCredential.user_id == user_id
            )
        )
        assert stored.attempts == 5
        assert stored.consumed_at is not None

    blocked = client.post(
        "/api/auth/password/recover",
        json={
            "email": user["email"],
            "recovery_credential": recovery_credential,
            "new_password": "Blocked-Recovery-Password-123!",
        },
    )
    assert blocked.status_code == 400
    assert sign_in(
        client,
        user["email"],
        "Workspace-Member-Password-123!",
    )[1]["email"] == user["email"]


def test_password_recovery_completion_is_rate_limited_by_client_ip(client):
    payload = {
        "email": "member@example.com",
        "recovery_credential": "x" * 40,
        "new_password": "Rate-Limited-Recovery-123!",
    }
    for _ in range(10):
        response = client.post("/api/auth/password/recover", json=payload)
        assert response.status_code == 400

    limited = client.post("/api/auth/password/recover", json=payload)
    assert limited.status_code == 429


def test_admin_recovery_issuance_is_limited_and_admin_cannot_recover_self(client):
    admin_token, admin = bootstrap(client)
    user_id, _, _ = create_active_user(client, admin_token)

    self_recovery = client.post(
        f"/api/admin/users/{admin['id']}/password-recovery",
        headers=auth(admin_token),
    )
    assert self_recovery.status_code == 403

    credentials = [
        issue_credential(client, admin_token, user_id)
        for _ in range(3)
    ]
    assert len(set(credentials)) == 3
    limited = client.post(
        f"/api/admin/users/{user_id}/password-recovery",
        headers=auth(admin_token),
    )
    assert limited.status_code == 429


def test_local_super_admin_recovery_updates_identifier_and_password_in_place(client):
    admin_token, admin = bootstrap(client)
    before_summary = client.get(
        "/api/financials/summary",
        headers=auth(admin_token),
    ).json()

    with SessionLocal() as db:
        existing = db.get(User, admin["id"])
        existing_id = existing.id
        existing_workspace_id = existing.organization_id
        recover_super_admin_account(
            db,
            admin["id"],
            "recovered.admin",
            "Locally-Recovered-Admin-123!",
        )

    assert client.get("/api/auth/me", headers=auth(admin_token)).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={
            "identifier": admin["identifier"],
            "password": "Strong-Admin-Password-123!",
        },
    ).status_code == 401
    new_token, recovered_admin = sign_in(
        client,
        "recovered.admin",
        "Locally-Recovered-Admin-123!",
    )
    assert recovered_admin["id"] == existing_id
    assert recovered_admin["identifier"] == "recovered.admin"
    assert recovered_admin["email"] is None
    assert recovered_admin["role"] == "admin"
    assert client.get("/api/auth/me", headers=auth(new_token)).status_code == 200
    after_summary = client.get(
        "/api/financials/summary",
        headers=auth(new_token),
    ).json()
    assert after_summary["records"] == before_summary["records"]
    with SessionLocal() as db:
        recovered = db.get(User, existing_id)
        assert recovered.organization_id == existing_workspace_id
        assert recovered.role == "admin"
        audit = db.scalar(
            select(AuditLog).where(
                AuditLog.action == "super_admin.credentials_recovered_locally"
            )
        )
        assert audit is not None
        assert "Locally-Recovered-Admin-123!" not in audit.detail


def test_local_super_admin_recovery_preserves_other_inactive_admins(client):
    admin_token, admin = bootstrap(client)
    with SessionLocal() as db:
        admin_user = db.scalar(select(User).where(User.email == admin["email"]))
        inactive_admin = User(
            organization_id=admin_user.organization_id,
            email="inactive-admin@example.com",
            full_name="Inactive Legacy Admin",
            password_hash=admin_user.password_hash,
            role="admin",
            is_active=False,
        )
        db.add(inactive_admin)
        db.commit()
        inactive_id = inactive_admin.id

        recover_super_admin_account(
            db,
            admin["id"],
            admin["email"],
            "Locally-Recovered-Admin-123!",
        )
        active_admins = db.scalars(
            select(User).where(User.role == "admin", User.is_active.is_(True))
        ).all()
        assert [user.id for user in active_admins] == [admin["id"]]
        assert db.get(User, inactive_id).is_active is False

    assert client.get("/api/auth/me", headers=auth(admin_token)).status_code == 401


def test_local_recovery_listing_never_displays_password_hash(client, capsys):
    _, admin = bootstrap(client)
    with SessionLocal() as db:
        stored_hash = db.get(User, admin["id"]).password_hash

    assert recover_super_admin.main(["--list"]) == 0
    output = capsys.readouterr().out
    assert f"ID {admin['id']}" in output
    assert admin["identifier"] in output
    assert stored_hash not in output


def test_local_recovery_cli_requires_typed_confirmation(client, monkeypatch):
    _, admin = bootstrap(client)
    answers = iter([str(admin["id"]), "new.admin", "no"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    assert recover_super_admin.main([]) == 1
    assert sign_in(
        client,
        admin["identifier"],
        "Strong-Admin-Password-123!",
    )[1]["id"] == admin["id"]
    with SessionLocal() as db:
        unchanged = db.get(User, admin["id"])
        assert unchanged.email == admin["identifier"]


def test_local_recovery_cli_updates_selected_account_after_confirmation(client, monkeypatch):
    _, admin = bootstrap(client)
    answers = iter([str(admin["id"]), "recovered.cli", f"RECOVER {admin['id']}"])
    passwords = iter([
        "Recovered-CLI-Password-123!",
        "Recovered-CLI-Password-123!",
    ])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    monkeypatch.setattr(recover_super_admin, "getpass", lambda _prompt: next(passwords))

    assert recover_super_admin.main([]) == 0
    _, recovered = sign_in(
        client,
        "recovered.cli",
        "Recovered-CLI-Password-123!",
    )
    assert recovered["id"] == admin["id"]
    assert recovered["role"] == "admin"


def test_super_admin_index_migration_is_idempotent_and_preserves_user_and_financial_data():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with test_engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, organization_id INTEGER NOT NULL, "
            "email TEXT NOT NULL, role TEXT NOT NULL, is_active INTEGER NOT NULL)"
        ))
        connection.execute(text(
            "CREATE TABLE financial_records (id INTEGER PRIMARY KEY, amount REAL NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO users VALUES (1, 1, 'admin@example.com', 'admin', 1), "
            "(2, 1, 'member@example.com', 'user', 1)"
        ))
        connection.execute(text(
            "INSERT INTO financial_records VALUES (1, 1250.5)"
        ))

    try:
        migrate_super_admin_index(test_engine)
        migrate_super_admin_index(test_engine)
        with test_engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM users")
            ).scalar_one() == 2
            assert connection.execute(
                text("SELECT id, amount FROM financial_records")
            ).one() == (1, 1250.5)
            indexes = connection.execute(
                text("PRAGMA index_list(users)")
            ).all()
            assert any(row[1] == "uq_users_one_active_admin_per_org" for row in indexes)
        with pytest.raises(IntegrityError):
            with test_engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO users VALUES (3, 1, 'second-admin@example.com', 'admin', 1)"
                ))
        with test_engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM users")
            ).scalar_one() == 2
    finally:
        test_engine.dispose()


def test_super_admin_index_migration_refuses_duplicates_without_changing_data():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with test_engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, organization_id INTEGER NOT NULL, "
            "email TEXT NOT NULL, role TEXT NOT NULL, is_active INTEGER NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO users VALUES (1, 1, 'admin1@example.com', 'admin', 1), "
            "(2, 1, 'admin2@example.com', 'admin', 1)"
        ))

    try:
        with pytest.raises(RuntimeError, match="Multiple active administrators"):
            migrate_super_admin_index(test_engine)
        with test_engine.connect() as connection:
            assert connection.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 2
            indexes = connection.execute(text("PRAGMA index_list(users)")).all()
            assert not any(row[1] == "uq_users_one_active_admin_per_org" for row in indexes)
    finally:
        test_engine.dispose()
