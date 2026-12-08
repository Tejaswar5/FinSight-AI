from __future__ import annotations

import httpx
from .config import LLM_PROVIDER, LLM_MODEL, GROQ_API_KEY, OPENAI_API_KEY, LLM_TIMEOUT_SECONDS


DEFAULT_MODELS = {"groq": "openai/gpt-oss-120b", "openai": "gpt-6-luna"}


def selected_model(provider: str | None = None, configured_model: str | None = None) -> str | None:
    provider = LLM_PROVIDER if provider is None else provider
    configured_model = LLM_MODEL if configured_model is None else configured_model
    if provider not in DEFAULT_MODELS:
        return configured_model or None
    return configured_model or DEFAULT_MODELS[provider]


def ai_status() -> dict:
    configured = (LLM_PROVIDER == "groq" and bool(GROQ_API_KEY)) or (LLM_PROVIDER == "openai" and bool(OPENAI_API_KEY))
    return {
        "provider": LLM_PROVIDER,
        "configured": configured,
        "mode": "hosted-llm" if configured else "deterministic-local",
        "embeddings": "disabled (lightweight lexical retrieval)",
        "model": selected_model(),
    }


def synthesize_answer(question: str, analysis: dict, evidence: list[dict]) -> tuple[str | None, str]:
    """Optional OpenAI-compatible completion. Numeric source-of-truth stays deterministic."""
    status = ai_status()
    if not status["configured"]:
        return None, "deterministic"
    if LLM_PROVIDER == "groq":
        endpoint, key = "https://api.groq.com/openai/v1/chat/completions", GROQ_API_KEY
        model = selected_model("groq")
    else:
        endpoint, key = "https://api.openai.com/v1/chat/completions", OPENAI_API_KEY
        model = selected_model("openai")
    context = "\n\n".join(f"[{item['source']}]\n{item['content']}" for item in evidence[:5])
    system = (
        "You are FinSight, an FP&A assistant. Use only the supplied deterministic metrics for numbers. "
        "Use retrieved document excerpts only as evidence, cite filenames, and say when evidence is insufficient. "
        "Do not invent financial figures, policies, or compliance conclusions. State that forecasts are estimates."
    )
    payload = {"model": model, "temperature": 0.1, "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": f"Question: {question}\n\nVerified analytics: {analysis}\n\nDocument excerpts:\n{context}"},
    ]}
    try:
        with httpx.Client(timeout=LLM_TIMEOUT_SECONDS) as client:
            response = client.post(endpoint, headers={"Authorization": f"Bearer {key}"}, json=payload)
            response.raise_for_status()
            answer = response.json()["choices"][0]["message"]["content"]
            return str(answer).strip(), "hosted-llm"
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None, "deterministic-fallback"
