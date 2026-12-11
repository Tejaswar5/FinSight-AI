import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "test-only-secret-with-more-than-forty-eight-characters-000000"
os.environ["LLM_PROVIDER"] = "none"
os.environ["APP_ENV"] = "test"

import pytest
from fastapi.testclient import TestClient
from app.database import Base, engine
from app.main import app

sent_otp_messages = []
sent_security_notifications = []

def fake_send_otp_email(recipient, code, purpose):
    sent_otp_messages.append((recipient, code, purpose))

def fake_send_security_notification(recipient, subject, body):
    sent_security_notifications.append((recipient, subject, body))

@pytest.fixture
def client(monkeypatch):
    from app import main
    monkeypatch.setattr(main, "send_otp_email", fake_send_otp_email)
    monkeypatch.setattr(main, "send_security_notification", fake_send_security_notification)
    main._recovery_attempts.clear()
    sent_otp_messages.clear()
    sent_security_notifications.clear()
    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)


def bootstrap(client: TestClient) -> tuple[str, dict]:
    response = client.post("/api/auth/bootstrap", json={
        "email": "admin@example.com",
        "full_name": "Workspace Admin",
        "password": "Strong-Admin-Password-123!",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    return body["access_token"], body["user"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def verified_login(client: TestClient, email: str, password: str) -> tuple[str, dict]:
    started = client.post("/api/auth/login", json={"email": email, "password": password})
    assert started.status_code == 202, started.text
    message = sent_otp_messages.pop()
    assert message[0] == email
    assert message[2] == "login"
    verified = client.post("/api/auth/otp/verify", json={
        "challenge_id": started.json()["challenge_id"], "code": message[1],
    })
    assert verified.status_code == 200, verified.text
    body = verified.json()
    return body["access_token"], body["user"]
