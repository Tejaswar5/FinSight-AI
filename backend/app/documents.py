"""Lightweight document extraction and BM25-style lexical retrieval.

This intentionally avoids heavyweight embedding models and vector databases so a
local Windows setup remains small. Documents are scoped to the authenticated org.
"""
from __future__ import annotations

from collections import Counter
from io import BytesIO
import math
import re
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Document

_WORD = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_'-]{1,}")
_STOP = {"the", "and", "for", "that", "with", "from", "this", "are", "was", "were", "you", "your", "our", "has", "have", "had", "not", "but", "can", "will", "into", "than", "then", "when", "what", "which", "who", "how", "why", "where", "there", "their", "they", "them", "about", "above", "below"}


def tokenize(text: str) -> list[str]:
    return [word.lower() for word in _WORD.findall(text) if word.lower() not in _STOP]


def extract_document_text(filename: str, content: bytes) -> tuple[str, str]:
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix in {"txt", "md"}:
        return content.decode("utf-8-sig", errors="replace"), "text/plain"
    if suffix == "pdf":
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages), "application/pdf"
    raise ValueError("Supported document formats: PDF, TXT and MD.")


def split_chunks(text: str, size: int = 1100, overlap: int = 160) -> list[str]:
    normalized = re.sub(r"\r\n?", "\n", text).strip()
    if not normalized:
        return []
    chunks, start = [], 0
    while start < len(normalized):
        end = min(start + size, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind("\n", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(normalized):
            break
        start = max(start + 1, end - overlap)
    return chunks


def ingest_document(db: Session, organization_id: int, user_id: int, filename: str, content: bytes) -> dict:
    text, content_type = extract_document_text(filename, content)
    chunks = split_chunks(text)
    if not chunks:
        raise ValueError("No extractable text was found in the document.")
    existing = db.scalar(select(Document).where(Document.organization_id == organization_id, Document.filename == filename))
    if existing:
        try:
            from .ml.vector_store import delete_document_vectors
            delete_document_vectors(organization_id, existing.id)
        except Exception:
            pass
        db.delete(existing)
        db.flush()
    document = Document(organization_id=organization_id, uploaded_by=user_id, filename=filename, content_type=content_type, text_content="\n\n".join(chunks))
    db.add(document)
    db.flush()
    try:
        from .ml.vector_store import index_document_chunks
        vector_index = index_document_chunks(organization_id, document.id, filename, chunks)
    except Exception as exc:
        vector_index = {"indexed": False, "backend": "lexical", "reason": str(exc)[:240]}
    return {"document_id": document.id, "filename": filename, "chunks": len(chunks), "characters": len(text), "vector_index": vector_index}


def search_documents(db: Session, organization_id: int, query: str, limit: int = 5) -> list[dict]:
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return []
    docs = db.scalars(select(Document).where(Document.organization_id == organization_id).order_by(Document.created_at.desc())).all()
    candidates = []
    for document in docs:
        for index, chunk in enumerate(document.text_content.split("\n\n")):
            tokens = tokenize(chunk)
            if not tokens:
                continue
            counts = Counter(tokens)
            overlap = query_tokens.intersection(counts)
            if not overlap:
                continue
            # BM25-like scoring for a small local corpus.
            length_norm = 1 + 0.5 * len(tokens) / 250
            score = sum((1 + math.log1p(counts[token])) / length_norm for token in overlap)
            candidates.append({"score": round(score, 4), "document_id": document.id, "source": document.filename, "chunk": index, "content": chunk[:1600]})
    return sorted(candidates, key=lambda item: item["score"], reverse=True)[:limit]


def list_documents(db: Session, organization_id: int) -> list[dict]:
    docs = db.scalars(select(Document).where(Document.organization_id == organization_id).order_by(Document.created_at.desc())).all()
    return [{"id": doc.id, "filename": doc.filename, "content_type": doc.content_type, "created_at": doc.created_at.isoformat()} for doc in docs]
