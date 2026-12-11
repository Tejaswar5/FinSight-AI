from conftest import auth, bootstrap, verified_login, sent_otp_messages


def test_bootstrap_is_one_time_and_creates_admin(client):
    status = client.get("/api/auth/bootstrap-status")
    assert status.status_code == 200
    assert status.json()["needs_admin_setup"] is True

    token, user = bootstrap(client)
    assert user["role"] == "admin"
    assert user["all_features_access"] is True
    assert client.get("/api/auth/bootstrap-status").json()["needs_admin_setup"] is False

    second = client.post("/api/auth/bootstrap", json={
        "email": "second@example.com", "full_name": "Second Admin", "password": "Another-Strong-Password-123!",
    })
    assert second.status_code == 409
    assert client.get("/api/auth/me", headers=auth(token)).json()["email"] == "admin@example.com"


def test_registration_rejects_duplicate_workspace_email(client):
    bootstrap(client)
    duplicate = client.post("/api/auth/register", json={
        "email": "ADMIN@example.com", "full_name": "Duplicate Admin",
        "password": "Duplicate-Admin-Password-123!",
    })
    assert duplicate.status_code == 409
    assert sent_otp_messages == []


def test_invalid_and_expired_tokens_are_rejected(client, monkeypatch):
    from app import security

    token, _ = bootstrap(client)
    assert client.get("/api/auth/me", headers=auth("not-a-jwt")).status_code == 401
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200

    monkeypatch.setattr(security, "JWT_EXPIRE_MINUTES", -1)
    expired_token, _, _ = security.create_access_token(1)
    assert client.get("/api/auth/me", headers=auth(expired_token)).status_code == 401


def test_login_rate_limit_is_enforced_per_client_ip(client):
    from app import main

    main._login_attempts.clear()
    payload = {"email": "unknown@example.com", "password": "incorrect"}
    for _ in range(10):
        response = client.post("/api/auth/login", json=payload)
        assert response.status_code == 401
    limited = client.post("/api/auth/login", json=payload)
    assert limited.status_code == 429
    main._login_attempts.clear()


def test_auth_required_for_financial_data(client):
    response = client.get("/api/financials/summary")
    assert response.status_code == 401
    assert client.get("/api/forecast").status_code == 401
    assert client.get("/api/documents").status_code == 401


def test_workspace_user_has_all_features_but_not_admin_controls(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "standard@example.com", "full_name": "Standard User",
        "password": "Standard-User-Password-123!", "role": "user",
    })
    assert created.status_code == 201, created.text
    user_token, _ = verified_login(client, "standard@example.com", "Standard-User-Password-123!")

    assert client.get("/api/dashboard", headers=auth(user_token)).status_code == 200
    assert client.get("/api/financials/summary", headers=auth(user_token)).status_code == 200
    assert client.get("/api/financials/variance", headers=auth(user_token)).status_code == 200
    assert client.get("/api/financials/anomalies", headers=auth(user_token)).status_code == 200
    assert client.get("/api/forecast", headers=auth(user_token)).status_code == 200
    assert client.post("/api/scenario", headers=auth(user_token), json={"revenue": 1000}).status_code == 200
    assert client.get("/api/documents", headers=auth(user_token)).status_code == 200
    assert client.get("/api/documents/search?q=budget", headers=auth(user_token)).status_code == 200
    assert client.post(
        "/api/chat",
        headers=auth(user_token),
        json={"question": "Summarize workspace financial performance"},
    ).status_code == 200
    assert client.get("/api/reports/excel", headers=auth(user_token)).status_code == 200
    assert client.get("/api/admin/users", headers=auth(user_token)).status_code == 403
    assert client.get("/api/admin/overview", headers=auth(user_token)).status_code == 403


def test_plan_fields_are_rejected_by_user_management(client):
    admin_token, _ = bootstrap(client)
    base = {
        "email": "member@example.com",
        "full_name": "Workspace Member",
        "password": "Workspace-Member-Password-123!",
        "role": "user",
    }
    create_with_plan = client.post(
        "/api/admin/users",
        headers=auth(admin_token),
        json={**base, "plan": "premium"},
    )
    assert create_with_plan.status_code == 422

    created = client.post("/api/admin/users", headers=auth(admin_token), json=base)
    assert created.status_code == 201, created.text
    token, _ = verified_login(client, "member@example.com", "Workspace-Member-Password-123!")
    assert client.get("/api/forecast", headers=auth(token)).status_code == 200
    update_with_plan = client.patch(
        f"/api/admin/users/{created.json()['id']}",
        headers=auth(admin_token),
        json={"plan": "premium"},
    )
    assert update_with_plan.status_code == 422


def test_inactive_user_cannot_continue_using_existing_token(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "pause@example.com", "full_name": "Paused User",
        "password": "Paused-User-Password-123!", "role": "user",
    }).json()
    user_token, _ = verified_login(client, "pause@example.com", "Paused-User-Password-123!")
    changed = client.patch(f"/api/admin/users/{created['id']}", headers=auth(admin_token), json={"is_active": False})
    assert changed.status_code == 200
    assert client.get("/api/auth/me", headers=auth(user_token)).status_code == 401
    client.patch(f"/api/admin/users/{created['id']}", headers=auth(admin_token), json={"is_active": True})
    assert client.get("/api/auth/me", headers=auth(user_token)).status_code == 401


def test_admin_cannot_deactivate_self_or_remove_last_admin(client):
    token, user = bootstrap(client)
    self_update = client.patch(f"/api/admin/users/{user['id']}", headers=auth(token), json={"is_active": False})
    assert self_update.status_code == 400
    demote = client.patch(f"/api/admin/users/{user['id']}", headers=auth(token), json={"role": "user"})
    assert demote.status_code == 400


def test_password_change_requires_old_password_and_enforces_strength(client):
    token, _ = bootstrap(client)
    bad = client.post("/api/auth/password", headers=auth(token), json={
        "current_password": "wrong", "new_password": "New-Strong-Password-123!",
    })
    assert bad.status_code == 400
    weak = client.post("/api/auth/password", headers=auth(token), json={
        "current_password": "Strong-Admin-Password-123!", "new_password": "short",
    })
    assert weak.status_code == 422
    good = client.post("/api/auth/password", headers=auth(token), json={
        "current_password": "Strong-Admin-Password-123!", "new_password": "New-Strong-Password-123!",
    })
    assert good.status_code == 200
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401
    assert client.post("/api/auth/login", json={"email": "admin@example.com", "password": "New-Strong-Password-123!"}).status_code == 202


def test_logout_revokes_server_side_session(client):
    token, _ = bootstrap(client)
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200
    logged_out = client.post("/api/auth/logout", headers=auth(token))
    assert logged_out.status_code == 200
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401


def test_admin_overview_reports_workspace_records_without_plan_counts(client):
    token, _ = bootstrap(client)
    overview = client.get("/api/admin/overview", headers=auth(token))
    assert overview.status_code == 200
    assert overview.json()["users"] == 1
    assert overview.json()["financial_records"] == 16
    assert "premium_users" not in overview.json()


def test_production_bootstrap_requires_one_time_setup_key(client, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "APP_ENV", "production")
    monkeypatch.setattr(main, "BOOTSTRAP_SECRET", "production-bootstrap-secret-0123456789-abcdef")
    payload = {
        "email": "secure-admin@example.com",
        "full_name": "Secure Admin",
        "password": "Secure-Admin-Password-123!",
    }

    missing = client.post("/api/auth/bootstrap", json=payload)
    assert missing.status_code == 403

    wrong = client.post("/api/auth/bootstrap", json={**payload, "bootstrap_secret": "incorrect"})
    assert wrong.status_code == 403

    valid = client.post("/api/auth/bootstrap", json={**payload, "bootstrap_secret": main.BOOTSTRAP_SECRET})
    assert valid.status_code == 200, valid.text
    assert valid.json()["user"]["role"] == "admin"



def test_public_registration_requires_email_otp_before_account_creation(client):
    started = client.post("/api/auth/register", json={
        "email": "new-user@example.com", "full_name": "New User",
        "password": "New-User-Password-123!",
    })
    assert started.status_code == 202, started.text
    challenge_id = started.json()["challenge_id"]
    assert client.get("/api/auth/bootstrap-status").json()["needs_admin_setup"] is True
    recipient, code, purpose = sent_otp_messages.pop()
    assert recipient == "new-user@example.com" and purpose == "register"

    verified = client.post("/api/auth/otp/verify", json={"challenge_id": challenge_id, "code": code})
    assert verified.status_code == 200, verified.text
    assert verified.json()["user"]["role"] == "user"
    assert client.get("/api/auth/bootstrap-status").json()["needs_admin_setup"] is False
    assert client.get("/api/auth/me", headers=auth(verified.json()["access_token"])).status_code == 200


def test_login_otp_is_single_use_and_password_alone_does_not_issue_token(client):
    bootstrap(client)
    started = client.post("/api/auth/login", json={
        "email": "admin@example.com", "password": "Strong-Admin-Password-123!",
    })
    assert started.status_code == 202
    recipient, code, purpose = sent_otp_messages.pop()
    assert recipient == "admin@example.com" and purpose == "login"
    challenge_id = started.json()["challenge_id"]
    verified = client.post("/api/auth/otp/verify", json={"challenge_id": challenge_id, "code": code})
    assert verified.status_code == 200
    assert verified.json()["access_token"]
    replay = client.post("/api/auth/otp/verify", json={"challenge_id": challenge_id, "code": code})
    assert replay.status_code == 400


def test_otp_rejects_wrong_codes_and_resend_cooldown(client):
    started = client.post("/api/auth/register", json={
        "email": "otp@example.com", "full_name": "OTP User",
        "password": "OTP-User-Password-123!",
    })
    assert started.status_code == 202
    challenge_id = started.json()["challenge_id"]
    _, actual_code, _ = sent_otp_messages.pop()
    wrong_code = "000000" if actual_code != "000000" else "000001"
    wrong = client.post("/api/auth/otp/verify", json={"challenge_id": challenge_id, "code": wrong_code})
    assert wrong.status_code == 400
    resend = client.post("/api/auth/otp/resend", json={"challenge_id": challenge_id})
    assert resend.status_code == 429


def test_otp_expiration_and_attempt_limit(client):
    from datetime import datetime, timedelta, timezone
    from app.database import SessionLocal
    from app.models import OTPChallenge

    started = client.post("/api/auth/register", json={
        "email": "expired@example.com", "full_name": "Expired User",
        "password": "Expired-User-Password-123!",
    })
    expired_id = started.json()["challenge_id"]
    with SessionLocal() as db:
        challenge = db.get(OTPChallenge, expired_id)
        challenge.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    expired = client.post("/api/auth/otp/verify", json={
        "challenge_id": expired_id, "code": sent_otp_messages.pop()[1],
    })
    assert expired.status_code == 400
    assert "expired" in expired.json()["detail"].lower()

    started = client.post("/api/auth/register", json={
        "email": "attempts@example.com", "full_name": "Attempt User",
        "password": "Attempt-User-Password-123!",
    })
    challenge_id = started.json()["challenge_id"]
    actual_code = sent_otp_messages.pop()[1]
    wrong_code = "000000" if actual_code != "000000" else "000001"
    for _ in range(5):
        response = client.post("/api/auth/otp/verify", json={
            "challenge_id": challenge_id, "code": wrong_code,
        })
        assert response.status_code == 400
    blocked = client.post("/api/auth/otp/verify", json={
        "challenge_id": challenge_id, "code": actual_code,
    })
    assert blocked.status_code == 400


def test_resending_otp_invalidates_the_previous_code(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app import main
    from app.database import SessionLocal
    from app.models import OTPChallenge

    started = client.post("/api/auth/register", json={
        "email": "resend@example.com", "full_name": "Resend User",
        "password": "Resend-User-Password-123!",
    })
    challenge_id = started.json()["challenge_id"]
    previous_code = sent_otp_messages.pop()[1]
    monkeypatch.setattr(
        main.secrets,
        "randbelow",
        lambda _limit: (int(previous_code) + 1) % 1_000_000,
    )
    with SessionLocal() as db:
        challenge = db.get(OTPChallenge, challenge_id)
        challenge.last_sent_at = datetime.now(timezone.utc) - timedelta(seconds=61)
        db.commit()

    resent = client.post("/api/auth/otp/resend", json={"challenge_id": challenge_id})
    assert resent.status_code == 200
    new_code = sent_otp_messages.pop()[1]
    assert new_code != previous_code

    old_code = client.post("/api/auth/otp/verify", json={
        "challenge_id": challenge_id, "code": previous_code,
    })
    assert old_code.status_code == 400
    verified = client.post("/api/auth/otp/verify", json={
        "challenge_id": challenge_id, "code": new_code,
    })
    assert verified.status_code == 200


def test_email_delivery_failure_does_not_create_challenge_or_session(client, monkeypatch):
    from sqlalchemy import func, select
    from app import main
    from app.database import SessionLocal
    from app.email_otp import EmailDeliveryError
    from app.models import AuthSession, OTPChallenge, User

    bootstrap(client)

    def fail_delivery(*_args):
        raise EmailDeliveryError("Gmail could not send the verification email.")

    monkeypatch.setattr(main, "send_otp_email", fail_delivery)

    registration = client.post("/api/auth/register", json={
        "email": "delivery-failure@example.com", "full_name": "Delivery Failure",
        "password": "Delivery-Failure-Password-123!",
    })
    login = client.post("/api/auth/login", json={
        "email": "admin@example.com", "password": "Strong-Admin-Password-123!",
    })
    assert registration.status_code == 503
    assert login.status_code == 503

    with SessionLocal() as db:
        assert db.scalar(select(func.count(User.id))) == 1
        assert db.scalar(select(func.count(OTPChallenge.id))) == 0
        assert db.scalar(select(func.count(AuthSession.id))) == 1
