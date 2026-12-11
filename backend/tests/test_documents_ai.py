from conftest import auth, bootstrap, verified_login


def workspace_user(client):
    admin_token, _ = bootstrap(client)
    created = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "premium@example.com", "full_name": "Premium User",
        "password": "Premium-User-Password-123!", "role": "user",
    }).json()
    token, _ = verified_login(client, "premium@example.com", "Premium-User-Password-123!")
    return token


def test_document_ingest_and_search(client):
    token = workspace_user(client)
    text = b"Travel policy: all international travel above INR 100000 requires CFO approval. Department managers must attach receipts."
    uploaded = client.post("/api/documents/upload", headers=auth(token), files={"file": ("travel-policy.txt", text, "text/plain")})
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["chunks"] >= 1
    found = client.get("/api/documents/search?q=CFO+approval+international+travel", headers=auth(token))
    assert found.status_code == 200
    assert found.json()["results"]
    assert found.json()["results"][0]["source"] == "travel-policy.txt"


def test_document_search_is_org_scoped_and_available_to_workspace_users(client, monkeypatch):
    from app.database import SessionLocal
    from app.models import Document, Organization
    from app.ml import hybrid_rag

    admin_token, _ = bootstrap(client)
    with SessionLocal() as db:
        other = Organization(name="Isolated Documents", slug="isolated-documents")
        db.add(other)
        db.flush()
        db.add(Document(
            organization_id=other.id, uploaded_by=None, filename="private.txt",
            content_type="text/plain", text_content="restricted-acquisition-phrase",
        ))
        db.commit()
    monkeypatch.setattr(hybrid_rag, "create_vector_store", lambda: None)
    assert client.get("/api/documents", headers=auth(admin_token)).json() == []
    search = client.get(
        "/api/documents/search?q=restricted-acquisition-phrase",
        headers=auth(admin_token),
    )
    assert search.status_code == 200
    assert search.json()["results"] == []

    standard = client.post("/api/admin/users", headers=auth(admin_token), json={
        "email": "basic@example.com", "full_name": "Basic User",
        "password": "Basic-User-Password-123!", "role": "user",
    }).json()
    standard_token, _ = verified_login(client, "basic@example.com", "Basic-User-Password-123!")
    assert client.get("/api/documents", headers=auth(standard_token)).json() == []
    uploaded = client.post(
        "/api/documents/upload",
        headers=auth(standard_token),
        files={"file": ("doc.txt", b"approval policy", "text/plain")},
    )
    assert uploaded.status_code == 200
    assert client.get("/api/documents", headers=auth(standard_token)).json()[0]["filename"] == "doc.txt"


def test_ai_status_does_not_expose_keys(client):
    token, _ = bootstrap(client)
    status = client.get("/api/ai/status", headers=auth(token))
    assert status.status_code == 200
    assert status.json()["configured"] is False
    assert "GROQ_API_KEY" not in status.text
    assert "OPENAI_API_KEY" not in status.text


def test_chat_falls_back_to_deterministic_answer(client):
    token = workspace_user(client)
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
