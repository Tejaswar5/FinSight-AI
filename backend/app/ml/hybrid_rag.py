from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

from sqlalchemy.orm import Session

from ..documents import search_documents
from .vector_store import create_vector_store


def hybrid_search_documents(db: Session, organization_id: int, query: str, limit: int = 5) -> tuple[list[dict], str]:
    """Organization-scoped lexical + dense retrieval fused with reciprocal-rank fusion."""
    lexical = search_documents(db, organization_id, query, limit=max(limit * 3, 10))
    semantic: list[dict] = []
    backend = "lexical-only"
    try:
        store = create_vector_store()
        if store is not None:
            backend = store.name
            semantic = store.search(organization_id, query, limit=max(limit * 3, 10))
    except Exception:
        semantic = []

    # Guard against orphaned records left by a failed best-effort vector deletion.
    if semantic:
        # A vector result can be valid even when it does not match the lexical query;
        # verify its tenant/document membership from SQL via a scoped ID lookup.
        from ..models import Document
        from sqlalchemy import select
        current_ids = set(db.scalars(select(Document.id).where(Document.organization_id == organization_id)).all())
        semantic = [item for item in semantic if int(item.get("document_id", -1)) in current_ids]

    scores: dict[tuple[int, int], float] = defaultdict(float)
    payloads: dict[tuple[int, int], dict] = {}
    for rank, item in enumerate(lexical, start=1):
        key = (int(item["document_id"]), int(item["chunk"]))
        scores[key] += 1.0 / (60 + rank)
        payloads[key] = {**item, "retrieval": "lexical"}
    for rank, item in enumerate(semantic, start=1):
        key = (int(item["document_id"]), int(item["chunk"]))
        scores[key] += 1.0 / (60 + rank)
        existing = payloads.get(key, {})
        payloads[key] = {**existing, **item, "retrieval": "hybrid" if existing else "semantic"}
    merged = [{**payloads[key], "score": round(score, 6)} for key, score in scores.items()]

    # Optional CrossEncoder reranking. If weights are not present or cannot be loaded,
    # reciprocal-rank fusion remains the deterministic fallback.
    if semantic and merged:
        try:
            import os
            reranker = _get_reranker(os.getenv("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"))
            rerank_scores = reranker.predict([(query, item["content"]) for item in merged])
            for item, score in zip(merged, rerank_scores):
                item["rerank_score"] = float(score)
            merged.sort(key=lambda item: item.get("rerank_score", item["score"]), reverse=True)
            backend += "+cross-encoder"
        except Exception:
            merged.sort(key=lambda item: item["score"], reverse=True)
    else:
        merged.sort(key=lambda item: item["score"], reverse=True)

    results = merged[:max(1, min(limit, 20))]
    # Standard LangChain Document objects are used as the internal RAG envelope when
    # the optional LangChain stack is installed; the public response remains JSON-safe.
    try:
        from langchain_core.documents import Document as LCDocument
        from langchain_core.runnables import RunnableLambda
        to_documents = RunnableLambda(lambda rows: [LCDocument(page_content=row["content"], metadata={k: v for k, v in row.items() if k != "content"}) for row in rows])
        to_payload = RunnableLambda(lambda docs: [{"content": doc.page_content, **doc.metadata} for doc in docs])
        results = (to_documents | to_payload).invoke(results)
        # LangChain is an internal document wrapper, not a retrieval backend.
    except Exception:
        pass
    return results, backend


@lru_cache(maxsize=2)
def _get_reranker(model_name: str):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(model_name)
