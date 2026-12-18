from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from sentinelgate.core.database import init_db, managed_connection
from sentinelgate.services.cache import SemanticCache


def messages(prompt):
    return [{"role": "user", "content": prompt}]


def response(text):
    return {"choices": [{"message": {"content": text}}]}


class FakeEmbedder:
    def embed(self, texts):
        for text in texts:
            vector = np.zeros(384, dtype=np.float32)
            vector[0 if "target" in text else 1] = 1.0
            yield vector


@pytest.fixture
def cache(tmp_path, monkeypatch):
    def init_embedder(self):
        self.embedding_model = FakeEmbedder()
        self.model_status = "ready"

    monkeypatch.setattr(SemanticCache, "_init_embedder", init_embedder)
    path = str(tmp_path / "cache.db")
    init_db(path)
    return SemanticCache(db_path=path)


def test_semantic_scan_crosses_batch_boundary(cache):
    assert cache.store(messages("target original"), "model", response("right answer"))
    for i in range(260):
        assert cache.store(messages(f"other {i}"), "model", response("other answer"))
    result = cache.lookup(messages("target paraphrase"), "model")
    assert result is not None
    assert result[0]["choices"][0]["message"]["content"] == "right answer"
    assert result[1] == pytest.approx(1.0)


def test_semantic_candidate_limit_preserves_exact_lookup(cache):
    cache.max_semantic_candidates = 2
    cache.store(messages("target original"), "model", response("old answer"))
    for i in range(3):
        cache.store(messages(f"other {i}"), "model", response("other answer"))
    assert cache.lookup(messages("target paraphrase"), "model") is None
    assert cache.lookup(messages("target original"), "model") is not None


def test_corrupt_and_legacy_embeddings_are_ignored(cache):
    cache.store(messages("target original"), "model", response("right answer"))
    with managed_connection(cache.db_path) as conn:
        conn.execute("UPDATE semantic_cache SET embedding = ?", (b"bad",))
    assert cache.lookup(messages("target paraphrase"), "model") is None
    assert cache.lookup(messages("target original"), "model") is not None


def test_embedding_failure_never_stores_hash_vector(cache):
    class BrokenEmbedder:
        def embed(self, texts):
            raise RuntimeError("unavailable")

    cache.embedding_model = BrokenEmbedder()
    assert cache.store(messages("target original"), "model", response("right answer"))
    with managed_connection(cache.db_path) as conn:
        assert conn.execute("SELECT embedding FROM semantic_cache").fetchone()[0] == b""
    assert cache.lookup(messages("target original"), "model") is not None
    assert cache.lookup(messages("target paraphrase"), "model") is None


def test_atomic_duplicate_replacement(cache):
    def store(i):
        return cache.store(messages("target"), "model", response(f"answer {i}"))

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(pool.map(store, range(24)))
    with managed_connection(cache.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM semantic_cache").fetchone()[0] == 1


def test_canonical_hash_preserves_message_boundaries(cache):
    one = messages("hello\nuser: world")
    two = messages("hello") + messages("world")
    assert cache.compute_key_components(one, "model") != cache.compute_key_components(two, "model")


def test_expired_rows_pruned_on_write(cache):
    cache.store(messages("target old"), "model", response("old"))
    with managed_connection(cache.db_path) as conn:
        conn.execute("UPDATE semantic_cache SET expires_at = 0")
    cache.store(messages("target new"), "model", response("new"))
    with managed_connection(cache.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM semantic_cache").fetchone()[0] == 1


def test_semantic_scan_stays_in_tenant_partition(cache):
    cache.store(messages("target original"), "model", response("private"), tenant_id="a")
    assert cache.lookup(messages("target paraphrase"), "model", tenant_id="b") is None
    assert cache.lookup(messages("target paraphrase"), "model", tenant_id="a") is not None


def test_oversized_response_not_persisted(cache):
    assert not cache.store(messages("target"), "model", response("x" * (1024 * 1024 + 1)))
