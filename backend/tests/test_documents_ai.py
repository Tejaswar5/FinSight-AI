from conftest import auth, bootstrap


def premium_user(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "premium@example.com", "full_name": "Premium User",
        "password": "Premium-User-Password-123!", "role": "user", "plan": "premium",
    }).json()
    login = client.post("/api/auth/login", json={"email": "premium@example.com", "password": "Premium-User-Password-123!"})
    return login.json()["access_token"]


def test_document_ingest_and_search(client):
    token = premium_user(client)
    text = b"Travel policy: all international travel above INR 100000 requires CFO approval. Department managers must attach receipts."
    uploaded = client.post("/api/documents/upload", headers=auth(token), files={"file": ("travel-policy.txt", text, "text/plain")})
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["chunks"] >= 1
    found = client.get("/api/documents/search?q=CFO+approval+international+travel", headers=auth(token))
    assert found.status_code == 200
    assert found.json()["results"]
    assert found.json()["results"][0]["source"] == "travel-policy.txt"


def test_document_search_is_org_scoped_and_requires_premium(client):
    admin_token, _ = bootstrap(client)
    standard = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "basic@example.com", "full_name": "Basic User",
        "password": "Basic-User-Password-123!", "role": "user", "plan": "standard",
    }).json()
    standard_token = client.post("/api/auth/login", json={"email": "basic@example.com", "password": "Basic-User-Password-123!"}).json()["access_token"]
    assert client.get("/api/documents", headers=auth(standard_token)).status_code == 402
    assert client.post("/api/documents/upload", headers=auth(standard_token), files={"file": ("doc.txt", b"approval policy", "text/plain")}).status_code == 402


def test_ai_status_does_not_expose_keys(client):
    token, _ = bootstrap(client)
    status = client.get("/api/ai/status", headers=auth(token))
    assert status.status_code == 200
    assert status.json()["configured"] is False
    assert "GROQ_API_KEY" not in status.text
    assert "OPENAI_API_KEY" not in status.text


def test_chat_falls_back_to_deterministic_answer(client):
    token = premium_user(client)
    response = client.post("/api/chat", headers=auth(token), json={"question": "Summarize financial performance"})
    assert response.status_code == 200
    assert "budget" in response.json()["answer"].lower()
    assert response.json()["mode"] == "deterministic"
    assert [step["stage"] for step in response.json()["workflow"]] == [
        "intent_classification", "workspace_retrieval", "deterministic_financial_analysis", "answer_synthesis",
    ]


def test_hosted_ai_uses_current_default_provider_models(monkeypatch):
    from app import ai

    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "Grounded explanation."}}]}

    class FakeClient:
        def __init__(self, timeout):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, endpoint, headers, json):
            calls.append({"endpoint": endpoint, "headers": headers, "payload": json})
            return FakeResponse()

    monkeypatch.setattr(ai.httpx, "Client", FakeClient)
    monkeypatch.setattr(ai, "LLM_MODEL", "")
    monkeypatch.setattr(ai, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(ai, "GROQ_API_KEY", "test-groq-key")
    monkeypatch.setattr(ai, "OPENAI_API_KEY", "")

    answer, mode = ai.synthesize_answer("Why is spend over budget?", {"variance": 10}, [])

    assert answer == "Grounded explanation."
    assert mode == "hosted-llm"
    assert calls[-1]["endpoint"] == "https://api.groq.com/openai/v1/chat/completions"
    assert calls[-1]["payload"]["model"] == "openai/gpt-oss-120b"

    monkeypatch.setattr(ai, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(ai, "OPENAI_API_KEY", "test-openai-key")
    answer, mode = ai.synthesize_answer("Explain the forecast", {"periods": 4}, [])

    assert answer == "Grounded explanation."
    assert mode == "hosted-llm"
    assert calls[-1]["endpoint"] == "https://api.openai.com/v1/chat/completions"
    assert calls[-1]["payload"]["model"] == "gpt-6-luna"


def test_hosted_ai_respects_explicit_model_override(monkeypatch):
    from app import ai

    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "Configured model response."}}]}

    class FakeClient:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, endpoint, headers, json):
            calls.append(json["model"])
            return FakeResponse()

    monkeypatch.setattr(ai.httpx, "Client", FakeClient)
    monkeypatch.setattr(ai, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(ai, "LLM_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setattr(ai, "GROQ_API_KEY", "test-groq-key")

    answer, mode = ai.synthesize_answer("Summarize", {}, [])

    assert answer == "Configured model response."
    assert mode == "hosted-llm"
    assert calls == ["openai/gpt-oss-20b"]
