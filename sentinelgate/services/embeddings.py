from __future__ import annotations

import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from sentinelgate.services.embedding_contract import (
    MODEL_NAME,
    MODEL_REPOSITORY,
    MODEL_REVISION,
    verify_model_files,
)


@dataclass(frozen=True)
class EmbeddingContract:
    model: str = MODEL_NAME
    revision: str = MODEL_REVISION
    dimensions: int = 384
    dtype: str = "<f4"
    normalization: str = "l2"
    schema: int = 1

    @property
    def identity(self) -> str:
        return ":".join(
            map(
                str,
                (
                    self.schema,
                    self.model,
                    self.revision,
                    self.dimensions,
                    self.dtype,
                    self.normalization,
                ),
            )
        )


BGE_CONTRACT = EmbeddingContract()
_EMBEDDER_LOCK = threading.Lock()
_EMBEDDER: Any = None
_EMBEDDER_KEY: tuple[object, Path] | None = None


class EmbeddingUnavailable(RuntimeError):
    """The configured embedding space could not produce a usable vector."""


def normalized_vector(raw: Any) -> np.ndarray:
    vector = np.asarray(raw)
    if vector.shape != (BGE_CONTRACT.dimensions,) or vector.dtype.kind != "f":
        raise EmbeddingUnavailable("Unexpected embedding dimensions or representation.")
    if not np.isfinite(vector).all():
        raise EmbeddingUnavailable("Non-finite embedding.")
    wide = vector.astype(np.float64)
    norm = float(np.linalg.norm(wide))
    if not np.isfinite(norm) or norm <= 0:
        raise EmbeddingUnavailable("Invalid embedding norm.")
    return np.asarray(wide / norm, dtype=BGE_CONTRACT.dtype)


def get_shared_text_embedding(model_name: str = MODEL_NAME) -> Any:
    """Load only the verified snapshot and share its bounded ONNX session."""
    # The SDK can start its native uploader during initialization.
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
    from fastembed import TextEmbedding

    if model_name != MODEL_NAME:
        raise EmbeddingUnavailable("Unknown embedding model.")
    cache = Path(
        os.getenv("FASTEMBED_CACHE_PATH", str(Path(tempfile.gettempdir()) / "fastembed_cache"))
    )
    snapshot = (
        cache / f"models--{MODEL_REPOSITORY.replace('/', '--')}" / "snapshots" / MODEL_REVISION
    )
    key = (TextEmbedding, snapshot)
    global _EMBEDDER, _EMBEDDER_KEY
    with _EMBEDDER_LOCK:
        if _EMBEDDER_KEY != key:
            verify_model_files(snapshot)
            _EMBEDDER = TextEmbedding(
                model_name=model_name,
                specific_model_path=str(snapshot),
                local_files_only=True,
                threads=1,
            )
            _EMBEDDER_KEY = key
        return _EMBEDDER
