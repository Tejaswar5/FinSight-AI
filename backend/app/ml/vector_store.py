from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Iterable

from ..config import VECTOR_STORE_DIR
from .embeddings import get_embedder

VECTOR_ROOT = VECTOR_STORE_DIR


class ChromaVectorStore:
    name = "chromadb"

    def __init__(self):
        import chromadb

        self.client = chromadb.PersistentClient(path=str(VECTOR_ROOT / "chroma"))
        self.collection = self.client.get_or_create_collection(
            name="finsight_financial_documents",
            metadata={"hnsw:space": "cosine"},
        )
        self.embedder = get_embedder()

    def upsert(self, organization_id: int, document_id: int, filename: str, chunks: list[str]) -> int:
        embeddings = self.embedder.encode(chunks)
        ids = [f"org-{organization_id}-doc-{document_id}-chunk-{index}" for index in range(len(chunks))]
        metadatas = [{"organization_id": int(organization_id), "document_id": int(document_id), "filename": filename, "chunk": int(index)} for index in range(len(chunks))]
        self.collection.upsert(ids=ids, documents=chunks, embeddings=embeddings, metadatas=metadatas)
        return len(ids)

    def delete_document(self, organization_id: int, document_id: int) -> None:
        self.collection.delete(where={"$and": [
            {"organization_id": {"$eq": int(organization_id)}},
            {"document_id": {"$eq": int(document_id)}},
        ]})

    def search(self, organization_id: int, query: str, limit: int = 10) -> list[dict]:
        embedding = self.embedder.encode([query])[0]
        response = self.collection.query(
            query_embeddings=[embedding], n_results=max(1, min(limit, 50)),
            where={"organization_id": {"$eq": int(organization_id)}},
            include=["documents", "metadatas", "distances"],
        )
        documents = (response.get("documents") or [[]])[0]
        metadatas = (response.get("metadatas") or [[]])[0]
        distances = (response.get("distances") or [[]])[0]
        results = []
        for content, metadata, distance in zip(documents, metadatas, distances):
            results.append({
                "document_id": int(metadata["document_id"]),
                "source": str(metadata["filename"]), "chunk": int(metadata["chunk"]),
                "content": str(content), "vector_score": round(1.0 - float(distance), 6),
            })
        return results


class FaissVectorStore:
    """FAISS inner-product index with an isolated index and metadata file per tenant."""

    name = "faiss"

    def __init__(self):
        import faiss
        self.faiss = faiss
        self.embedder = get_embedder()
        (VECTOR_ROOT / "faiss").mkdir(parents=True, exist_ok=True)

    def _paths(self, organization_id: int) -> tuple[Path, Path]:
        base = VECTOR_ROOT / "faiss" / f"organization-{int(organization_id)}"
        return base.with_suffix(".index"), base.with_suffix(".json")

    @staticmethod
    def _vector_id(record_id: str) -> int:
        # FAISS IDs are signed int64; mask the sign bit for cross-platform persistence.
        return int.from_bytes(hashlib.sha256(record_id.encode("utf-8")).digest()[:8], "big") & ((1 << 63) - 1)

    def _load(self, organization_id: int, dimension: int):
        index_path, meta_path = self._paths(organization_id)
        if index_path.exists():
            index = self.faiss.read_index(str(index_path))
            if index.d != dimension:
                index = self.faiss.IndexIDMap2(self.faiss.IndexFlatIP(dimension))
        else:
            index = self.faiss.IndexIDMap2(self.faiss.IndexFlatIP(dimension))
        metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        return index, metadata, index_path, meta_path

    def upsert(self, organization_id: int, document_id: int, filename: str, chunks: list[str]) -> int:
        import numpy as np
        vectors = np.asarray(self.embedder.encode(chunks), dtype="float32")
        index, metadata, index_path, meta_path = self._load(organization_id, int(vectors.shape[1]))
        ids = np.asarray([self._vector_id(f"{document_id}:{i}") for i in range(len(chunks))], dtype="int64")
        if len(ids):
            index.remove_ids(ids)
            index.add_with_ids(vectors, ids)
        for chunk_id, chunk, faiss_id in zip(range(len(chunks)), chunks, ids.tolist()):
            metadata[str(faiss_id)] = {"document_id": int(document_id), "source": filename, "chunk": int(chunk_id), "content": chunk}
        self.faiss.write_index(index, str(index_path))
        temp_path = meta_path.with_suffix(".json.tmp")
        temp_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        temp_path.replace(meta_path)
        return len(chunks)

    def delete_document(self, organization_id: int, document_id: int) -> None:
        index_path, meta_path = self._paths(organization_id)
        if not index_path.exists() or not meta_path.exists():
            return
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        remove_ids = [int(key) for key, value in metadata.items() if int(value["document_id"]) == int(document_id)]
        if remove_ids:
            index = self.faiss.read_index(str(index_path))
            import numpy as np
            index.remove_ids(np.asarray(remove_ids, dtype="int64"))
            self.faiss.write_index(index, str(index_path))
            for key in map(str, remove_ids):
                metadata.pop(key, None)
            meta_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

    def search(self, organization_id: int, query: str, limit: int = 10) -> list[dict]:
        import numpy as np
        index_path, meta_path = self._paths(organization_id)
        if not index_path.exists() or not meta_path.exists():
            return []
        index = self.faiss.read_index(str(index_path))
        vector = np.asarray(self.embedder.encode([query]), dtype="float32")
        scores, ids = index.search(vector, max(1, min(limit, 50)))
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        results = []
        for score, faiss_id in zip(scores[0].tolist(), ids[0].tolist()):
            record = metadata.get(str(int(faiss_id)))
            if record is not None and faiss_id >= 0:
                results.append({**record, "vector_score": round(float(score), 6)})
        return results


def create_vector_store():
    preference = os.getenv("VECTOR_STORE_BACKEND", "auto").lower()
    if preference in {"auto", "chroma", "chromadb"}:
        try:
            return ChromaVectorStore()
        except (ImportError, ModuleNotFoundError):
            if preference != "auto":
                raise
    if preference in {"auto", "faiss"}:
        try:
            return FaissVectorStore()
        except (ImportError, ModuleNotFoundError):
            if preference != "auto":
                raise
    if preference in {"none", "lexical", "auto", "chroma", "chromadb", "faiss"}:
        return None
    raise ValueError("VECTOR_STORE_BACKEND must be auto, chroma, faiss, or lexical.")


def index_document_chunks(organization_id: int, document_id: int, filename: str, chunks: list[str]) -> dict:
    store = create_vector_store()
    if store is None:
        return {"indexed": False, "backend": "lexical", "reason": "No vector database package is installed."}
    try:
        count = store.upsert(organization_id, document_id, filename, chunks)
        return {"indexed": True, "backend": store.name, "vectors": count}
    except Exception as exc:
        return {"indexed": False, "backend": store.name, "reason": str(exc)[:240]}


def delete_document_vectors(organization_id: int, document_id: int) -> None:
    try:
        store = create_vector_store()
        if store is not None:
            store.delete_document(organization_id, document_id)
    except Exception:
        # SQL document deletion remains authoritative; stale vector entries are filtered
        # against current SQL document IDs during hybrid retrieval.
        pass
