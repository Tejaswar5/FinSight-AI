from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, inspect

from app.database import SessionLocal, migrate_recovery_email_schema
from app.models import OTPChallenge
from conftest import auth, bootstrap, sent_otp_messages, sent_security_notifications


def test_password_recovery_is_generic_resends_and_revokes_sessions(client, monkeypatch):
    token, _ = bootstrap(client)
    started = client.post(
        "/api/auth/password/forgot",
        json={"email": "admin@example.com"},
    )
    assert started.status_code == 202
    throttled = client.post(
        "/api/auth/password/forgot",
        json={"email": "admin@example.com"},
    )
    assert throttled.status_code == 202
    assert throttled.json()["challenge_id"] == started.json()["challenge_id"]
    challenge_id = started.json()["challenge_id"]
    recipient, old_code, purpose = sent_otp_messages.pop()
    assert (recipient, purpose) == ("admin@example.com", "password_reset")

    unknown = client.post(
        "/api/auth/password/forgot",
        json={"email": "unknown@example.com"},
    )
    assert unknown.status_code == started.status_code
    assert unknown.json()["message"] == started.json()["message"]
    repeated_unknown = client.post(
        "/api/auth/password/forgot",
        json={"email": "unknown@example.com"},
    )
    assert repeated_unknown.json()["challenge_id"] == unknown.json()["challenge_id"]
    assert len(sent_otp_messages) == 0

    assert client.post(
        "/api/auth/otp/resend",
        json={"challenge_id": challenge_id},
    ).status_code == 429

    from app import main

    monkeypatch.setattr(
        main.secrets,
        "randbelow",
        lambda _limit: (int(old_code) + 1) % 1_000_000,
    )
    with SessionLocal() as db:
        challenge = db.get(OTPChallenge, challenge_id)
        challenge.last_sent_at = datetime.now(timezone.utc) - timedelta(seconds=61)
        db.commit()
    resent = client.post(
        "/api/auth/otp/resend",
        json={"challenge_id": challenge_id},
    )
    assert resent.status_code == 200
    assert "eligible" in resent.json()["message"]
    new_code = sent_otp_messages.pop()[1]
    assert new_code != old_code

    weak_code = client.post(
        "/api/auth/password/reset",
        json={
            "challenge_id": challenge_id,
            "code": old_code,
            "new_password": "New-Strong-Password-123!",
        },
    )
    assert weak_code.status_code == 400
    reset = client.post(
        "/api/auth/password/reset",
        json={
            "challenge_id": challenge_id,
            "code": new_code,
            "new_password": "New-Strong-Password-123!",
        },
    )
    assert reset.status_code == 200
    assert reset.json()["notification_sent"] is True
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401
    assert sent_security_notifications[0][0] == "admin@example.com"
    assert client.post(
        "/api/auth/password/reset",
        json={
            "challenge_id": challenge_id,
            "code": new_code,
            "new_password": "New-Strong-Password-123!",
        },
    ).status_code == 400
    sign_in = client.post(
        "/api/auth/login",
        json={
            "email": "admin@example.com",
            "password": "New-Strong-Password-123!",
        },
    )
    assert sign_in.status_code == 202
    login_message = sent_otp_messages.pop()
    assert login_message[0] == "admin@example.com"
    assert login_message[2] == "login"


def test_recovery_email_change_and_forgot_email_reveal_are_verified_and_single_use(client, monkeypatch):
    from app import main

    monkeypatch.setattr(main.secrets, "randbelow", lambda _limit: 123456)
    token, _ = bootstrap(client)
    unknown = client.post(
        "/api/auth/email/forgot",
        json={"recovery_email": "unknown@recovery.example"},
    )
    unknown_id = unknown.json()["challenge_id"]
    repeated_unknown = client.post(
        "/api/auth/email/forgot",
        json={"recovery_email": "unknown@recovery.example"},
    )
    assert repeated_unknown.json()["challenge_id"] == unknown_id
    with SessionLocal() as db:
        dummy = db.get(OTPChallenge, unknown_id)
        dummy.last_sent_at = datetime.now(timezone.utc) - timedelta(seconds=61)
        db.commit()
    unknown_resend = client.post(
        "/api/auth/otp/resend",
        json={"challenge_id": unknown_id},
    )
    assert unknown_resend.status_code == 200
    assert "eligible" in unknown_resend.json()["message"]
    unknown_wrong = client.post(
        "/api/auth/email/forgot/verify",
        json={"challenge_id": unknown_id, "code": "654321"},
    )
    assert unknown_wrong.status_code == 400
    assert unknown_wrong.json()["detail"] == "The verification code is incorrect."

    rejected = client.post(
        "/api/auth/recovery-email",
        headers=auth(token),
        json={
            "current_password": "incorrect",
            "recovery_email": "owner@recovery.example",
        },
    )
    assert rejected.status_code == 400

    started = client.post(
        "/api/auth/recovery-email",
        headers=auth(token),
        json={
            "current_password": "Strong-Admin-Password-123!",
            "recovery_email": "owner@recovery.example",
        },
    )
    assert started.status_code == 202
    challenge_id = started.json()["challenge_id"]
    recipient, code, purpose = sent_otp_messages.pop()
    assert (recipient, purpose) == ("owner@recovery.example", "recovery_change")

    generic_verify = client.post(
        "/api/auth/otp/verify",
        json={"challenge_id": challenge_id, "code": code},
    )
    assert generic_verify.status_code == 400

    verified = client.post(
        "/api/auth/recovery-email/verify",
        headers=auth(token),
        json={"challenge_id": challenge_id, "code": code},
    )
    assert verified.status_code == 200
    assert verified.json()["verified"] is True
    assert client.get(
        "/api/auth/recovery-email",
        headers=auth(token),
    ).json() == {
        "verified": True,
        "masked_email": "o****@recovery.example",
    }

    recovery = client.post(
        "/api/auth/email/forgot",
        json={"recovery_email": "owner@recovery.example"},
    )
    assert recovery.status_code == 202
    assert recovery.json()["message"] == unknown.json()["message"]
    repeated_recovery = client.post(
        "/api/auth/email/forgot",
        json={"recovery_email": "owner@recovery.example"},
    )
    assert repeated_recovery.status_code == 202
    assert repeated_recovery.json()["challenge_id"] == recovery.json()["challenge_id"]
    recovery_id = recovery.json()["challenge_id"]
    recipient, recovery_code, purpose = sent_otp_messages.pop()
    assert (recipient, purpose) == ("owner@recovery.example", "forgot_email")

    known_wrong = client.post(
        "/api/auth/email/forgot/verify",
        json={"challenge_id": recovery_id, "code": "654321"},
    )
    assert known_wrong.status_code == 400
    assert known_wrong.json()["detail"] == unknown_wrong.json()["detail"]

    verified_email = client.post(
        "/api/auth/email/forgot/verify",
        json={"challenge_id": recovery_id, "code": recovery_code},
    )
    assert verified_email.status_code == 200
    assert verified_email.json()["masked_emails"] == ["a****@example.com"]
    assert "admin@example.com" not in verified_email.text

    proof_token = verified_email.json()["proof_token"]
    revealed = client.post(
        "/api/auth/email/forgot/reveal",
        json={"proof_token": proof_token},
    )
    assert revealed.status_code == 200
    assert revealed.json()["emails"] == ["admin@example.com"]
    assert client.post(
        "/api/auth/email/forgot/reveal",
        json={"proof_token": proof_token},
    ).status_code == 400

    reset_started = client.post(
        "/api/auth/password/forgot",
        json={"email": "admin@example.com"},
    )
    reset_message = sent_otp_messages.pop()
    assert reset_message[0] == "owner@recovery.example"
    assert reset_message[2] == "password_reset"
    reset = client.post(
        "/api/auth/password/reset",
        json={
            "challenge_id": reset_started.json()["challenge_id"],
            "code": reset_message[1],
            "new_password": "New-Recovery-Password-456!",
        },
    )
    assert reset.status_code == 200


def test_recovery_otp_expiry_and_attempt_limit(client):
    bootstrap(client)
    started = client.post(
        "/api/auth/password/forgot",
        json={"email": "admin@example.com"},
    )
    challenge_id = started.json()["challenge_id"]
    code = sent_otp_messages.pop()[1]
    with SessionLocal() as db:
        challenge = db.get(OTPChallenge, challenge_id)
        challenge.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    expired = client.post(
        "/api/auth/password/reset",
        json={
            "challenge_id": challenge_id,
            "code": code,
            "new_password": "New-Recovery-Password-456!",
        },
    )
    assert expired.status_code == 400
    assert "expired" in expired.json()["detail"].lower()

    started = client.post(
        "/api/auth/password/forgot",
        json={"email": "admin@example.com"},
    )
    challenge_id = started.json()["challenge_id"]
    code = sent_otp_messages.pop()[1]
    wrong_code = "000000" if code != "000000" else "000001"
    for _ in range(5):
        response = client.post(
            "/api/auth/password/reset",
            json={
                "challenge_id": challenge_id,
                "code": wrong_code,
                "new_password": "New-Recovery-Password-456!",
            },
        )
        assert response.status_code == 400
    blocked = client.post(
        "/api/auth/password/reset",
        json={
            "challenge_id": challenge_id,
            "code": code,
            "new_password": "New-Recovery-Password-456!",
        },
    )
    assert blocked.status_code == 400


def test_legacy_user_table_migration_is_additive_and_idempotent(tmp_path):
    database_path = (tmp_path / "legacy.sqlite").as_posix()
    legacy_engine = create_engine(f"sqlite:///{database_path}")
    with legacy_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(320) NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO users (id, email) VALUES (1, 'kept@example.com')"
        )

    migrate_recovery_email_schema(legacy_engine)
    migrate_recovery_email_schema(legacy_engine)

    columns = {column["name"] for column in inspect(legacy_engine).get_columns("users")}
    assert {"id", "email", "recovery_email", "recovery_email_verified"} <= columns
    with legacy_engine.connect() as connection:
        record = connection.exec_driver_sql(
            "SELECT email, recovery_email, recovery_email_verified FROM users WHERE id = 1"
        ).one()
    assert record.email == "kept@example.com"
    assert record.recovery_email is None
    assert record.recovery_email_verified in (False, 0)
    legacy_engine.dispose()
