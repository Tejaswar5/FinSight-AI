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

@pytest.fixture
def client():
    from app import main
    main._login_attempts.clear()
    main._registration_attempts.clear()
    main._password_help_attempts.clear()
    main._password_recovery_attempts.clear()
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


def sign_in(client: TestClient, identifier: str, password: str) -> tuple[str, dict]:
    response = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert response.status_code == 200, response.text
    body = response.json()
    return body["access_token"], body["user"]
