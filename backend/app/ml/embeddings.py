from __future__ import annotations

import os
from functools import lru_cache
from typing import Sequence


class SentenceEmbeddingService:
    """Lazy, normalized SentenceTransformer embeddings; no model download at import time."""

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or os.getenv("EMBEDDING_MODEL", "baconnier/Finance_embedding_small_en-V1.5")
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            from .capabilities import _torch_device

            device = _torch_device().get("device", "cpu")
            self._model = SentenceTransformer(self.model_name, device=device)
        return self._model

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        clean = [str(text) for text in texts]
        if not clean:
            return []
        vectors = self._load().encode(clean, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
        return vectors.tolist()


@lru_cache(maxsize=2)
def get_embedder(model_name: str | None = None) -> SentenceEmbeddingService:
    return SentenceEmbeddingService(model_name)
