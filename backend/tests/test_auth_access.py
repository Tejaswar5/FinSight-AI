from conftest import auth, bootstrap, sign_in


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


def test_registration_rejects_duplicate_workspace_identifier(client):
    admin_token, _ = bootstrap(client)
    duplicate = client.post("/api/auth/register", json={
        "email": "ADMIN@example.com", "full_name": "Duplicate Admin",
        "password": "Duplicate-Admin-Password-123!",
    })
    assert duplicate.status_code == 409
    users = client.get("/api/admin/users", headers=auth(admin_token)).json()
    assert len(users) == 1
    assert users[0]["email"] == "admin@example.com"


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
        "password": "Standard-User-Password-123!",
    })
    assert created.status_code == 201, created.text
    user_token, _ = sign_in(client, "standard@example.com", "Standard-User-Password-123!")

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
    }
    create_with_plan = client.post(
        "/api/admin/users",
        headers=auth(admin_token),
        json={**base, "plan": "premium"},
    )
    assert create_with_plan.status_code == 422

    created = client.post("/api/admin/users", headers=auth(admin_token), json=base)
    assert created.status_code == 201, created.text
    token, _ = sign_in(client, "member@example.com", "Workspace-Member-Password-123!")
    assert client.get("/api/forecast", headers=auth(token)).status_code == 200
    update_with_plan = client.patch(
        f"/api/admin/users/{created.json()['id']}",
        headers=auth(admin_token),
        json={"plan": "premium"},
    )
    assert update_with_plan.status_code == 422
    promote = client.patch(
        f"/api/admin/users/{created.json()['id']}",
        headers=auth(admin_token),
        json={"role": "admin"},
    )
    assert promote.status_code == 422
    create_super_admin = client.post(
        "/api/admin/users",
        headers=auth(admin_token),
        json={**base, "email": "second-admin@example.com", "role": "admin"},
    )
    assert create_super_admin.status_code == 422


def test_inactive_user_cannot_continue_using_existing_token(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "pause@example.com", "full_name": "Paused User",
        "password": "Paused-User-Password-123!",
    }).json()
    user_token, _ = sign_in(client, "pause@example.com", "Paused-User-Password-123!")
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
    assert demote.status_code == 422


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
    assert client.post("/api/auth/login", json={"email": "admin@example.com", "password": "New-Strong-Password-123!"}).status_code == 200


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



def test_registration_activates_immediately_and_username_login_works(client):
    admin_token, _ = bootstrap(client)
    payload = {
        "identifier": "New.User_01",
        "password": "New-User-Password-123!",
    }
    registered = client.post("/api/auth/register", json=payload)
    assert registered.status_code == 201
    assert registered.json()["user"]["identifier"] == "new.user_01"
    assert registered.json()["user"]["username"] == "new.user_01"
    assert registered.json()["user"]["email"] is None
    assert registered.json()["user"]["is_active"] is True
    assert registered.json()["user"]["role"] == "user"
    assert "access_token" not in registered.json()

    login = client.post("/api/auth/login", json={
        "identifier": "NEW.USER_01",
        "password": payload["password"],
    })
    assert login.status_code == 200
    assert login.json()["user"]["id"] == registered.json()["user"]["id"]
    assert login.json()["user"]["role"] == "user"

    duplicate = client.post("/api/auth/register", json=payload)
    assert duplicate.status_code == 409

    users = client.get("/api/admin/users", headers=auth(admin_token)).json()
    registered_user = next(item for item in users if item["identifier"] == "new.user_01")
    assert registered_user["is_active"] is True
    assert registered_user["role"] == "user"


def test_registration_without_a_bootstrapped_workspace_is_rejected(client):
    response = client.post("/api/auth/register", json={
        "identifier": "new.user",
        "password": "New-User-Password-123!",
    })
    assert response.status_code == 503
    token, admin = bootstrap(client)
    assert admin["role"] == "admin"
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200


def test_registration_accepts_email_and_legacy_email_payloads(client):
    bootstrap(client)
    registered = client.post("/api/auth/register", json={
        "email": "New.Member@example.com",
        "full_name": "New Member",
        "password": "New-Member-Password-123!",
    })
    assert registered.status_code == 201
    assert registered.json()["user"]["identifier"] == "new.member@example.com"
    assert registered.json()["user"]["email"] == "new.member@example.com"
    assert sign_in(
        client,
        "new.member@example.com",
        "New-Member-Password-123!",
    )[1]["is_active"] is True


def test_login_rejects_conflicting_identifiers(client):
    bootstrap(client)
    response = client.post("/api/auth/login", json={
        "identifier": "admin@example.com",
        "email": "other@example.com",
        "password": "Strong-Admin-Password-123!",
    })
    assert response.status_code == 422


def test_password_help_is_generic_and_rate_limited(client):
    known = client.post("/api/auth/password/forgot", json={"email": "admin@example.com"})
    unknown = client.post("/api/auth/password/forgot", json={"email": "unknown@example.com"})
    assert known.status_code == 202
    assert unknown.status_code == known.status_code
    assert unknown.json() == known.json()
    for _ in range(18):
        response = client.post("/api/auth/password/forgot", json={"email": "other@example.com"})
        assert response.status_code == 202
    limited = client.post("/api/auth/password/forgot", json={"email": "admin@example.com"})
    assert limited.status_code == 429


def test_password_login_and_registration_have_no_smtp_or_otp_dependency(client):
    from app import main
    from app import config

    assert not any(name.startswith("SMTP_") for name in vars(config))
    auth_paths = {
        route.path
        for route in main.app.routes
        if route.path.startswith("/api/auth/")
    }
    assert not any(
        marker in path
        for path in auth_paths
        for marker in ("/otp", "email/forgot", "recovery-email")
    )
    token, _ = bootstrap(client)
    login = client.post("/api/auth/login", json={
        "email": "admin@example.com",
        "password": "Strong-Admin-Password-123!",
    })
    assert login.status_code == 200
    assert client.get("/api/auth/me", headers=auth(login.json()["access_token"])).status_code == 200
    assert client.post("/api/auth/otp/verify", json={}).status_code == 404
    assert client.post("/api/auth/email/forgot", json={}).status_code == 404
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200
