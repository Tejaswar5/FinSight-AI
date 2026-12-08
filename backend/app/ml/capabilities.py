from __future__ import annotations

import importlib.util
import os
from functools import lru_cache

PACKAGES = {
    "pytorch": "torch",
    "tensorflow": "tensorflow",
    "transformers": "transformers",
    "sentence_transformers": "sentence_transformers",
    "chromadb": "chromadb",
    "faiss": "faiss",
    "langchain": "langchain",
    "langgraph": "langgraph",
    "mlflow": "mlflow",
    "evidently": "evidently",
    "apscheduler": "apscheduler",
}


def _available(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


@lru_cache(maxsize=1)
def _torch_device() -> dict:
    if not _available("torch"):
        return {"available": False, "device": "cpu", "cuda": False, "gpu_name": None}
    try:
        import torch

        cuda = bool(torch.cuda.is_available())
        return {
            "available": True,
            "device": "cuda" if cuda else "cpu",
            "cuda": cuda,
            "gpu_name": torch.cuda.get_device_name(0) if cuda else None,
            "torch_version": getattr(torch, "__version__", "unknown"),
        }
    except Exception as exc:  # A broken CUDA runtime must not prevent CPU startup.
        return {"available": True, "device": "cpu", "cuda": False, "gpu_name": None, "device_warning": str(exc)[:240]}


def get_capabilities() -> dict:
    packages = {name: _available(module) for name, module in PACKAGES.items()}
    device = _torch_device()
    vector_backends = [name for name in ("chromadb", "faiss") if packages[name]]
    return {
        "packages": packages,
        "device": device,
        "features": {
            "deep_learning": packages["pytorch"] or packages["tensorflow"],
            "financial_transformers": packages["transformers"],
            "sentence_embeddings": packages["sentence_transformers"],
            "vector_storage": bool(vector_backends),
            "vector_backends": vector_backends,
            "hybrid_rag": bool(vector_backends) and packages["sentence_transformers"],
            "langchain": packages["langchain"],
            "multi_agent_graph": packages["langgraph"],
            "experiment_tracking": packages["mlflow"],
            "drift_monitoring": packages["evidently"],
            "scheduled_retraining": packages["apscheduler"] and os.getenv("AUTO_RETRAIN_ENABLED", "false").lower() in {"1", "true", "yes", "on"},
        },
        "notes": [
            "Optional packages are loaded lazily; the core application remains usable without them.",
            "CUDA is used only when PyTorch reports an available CUDA device; otherwise CPU is selected.",
            "The first embedding or FinBERT request may download model weights from Hugging Face.",
        ],
    }
