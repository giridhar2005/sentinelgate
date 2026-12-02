from __future__ import annotations

import threading
from typing import Any, Dict, Tuple

_EMBEDDER_CACHE: Dict[Tuple[str, int], Any] = {}
_EMBEDDER_LOCK = threading.Lock()


def get_shared_text_embedding(model_name: str = "BAAI/bge-small-en-v1.5") -> Any:
    """Return a process-wide FastEmbed TextEmbedding singleton keyed by model and class identity.

    Keying by ``id(TextEmbedding)`` avoids duplicating large ONNX sessions across
    app instances while still honoring test monkeypatches of ``fastembed.TextEmbedding``.
    """
    from fastembed import TextEmbedding

    key = (model_name, id(TextEmbedding))
    cached = _EMBEDDER_CACHE.get(key)
    if cached is not None:
        return cached

    with _EMBEDDER_LOCK:
        cached = _EMBEDDER_CACHE.get(key)
        if cached is None:
            cached = TextEmbedding(model_name=model_name)
            _EMBEDDER_CACHE[key] = cached
        return cached
