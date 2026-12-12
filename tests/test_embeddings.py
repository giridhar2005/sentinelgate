from __future__ import annotations

import os

import numpy as np
import pytest


@pytest.fixture
def fake_embedding(monkeypatch):
    from sentinelgate.services import embeddings

    class Embedder:
        def embed(self, texts, **kwargs):
            return (np.ones(384, dtype=np.float32) for _ in texts)

    monkeypatch.setattr(embeddings, "get_shared_text_embedding", Embedder)


def test_embeddings_single_input(test_app, fake_embedding):
    client, _ = test_app
    resp = client.post(
        "/v1/embeddings",
        json={"model": "text-embedding-3-small", "input": "Hello world from SentinelGate"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["object"] == "list"
    assert len(data["data"]) == 1
    assert data["data"][0]["object"] == "embedding"
    assert isinstance(data["data"][0]["embedding"], list)
    assert len(data["data"][0]["embedding"]) > 0
    assert "usage" in data
    assert "X-Request-ID" in resp.headers


def test_embeddings_batch_input(test_app, fake_embedding):
    client, _ = test_app
    resp = client.post(
        "/v1/embeddings",
        json={
            "model": "text-embedding-3-small",
            "input": ["Sentence one", "Sentence two", "Sentence three"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["data"]) == 3
    assert data["data"][1]["index"] == 1
    assert data["usage"]["total_tokens"] > 0


def test_shared_text_embedding_reuses_instance(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    import fastembed

    from sentinelgate.services import embeddings

    constructions = []

    class TestEmbedding:
        def __init__(self, model_name, **kwargs):
            assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
            constructions.append(model_name)

    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    monkeypatch.setattr(fastembed, "TextEmbedding", TestEmbedding)
    monkeypatch.setattr(embeddings, "verify_model_files", lambda path: None)
    with ThreadPoolExecutor(4) as workers:
        instances = list(workers.map(lambda _: embeddings.get_shared_text_embedding(), range(8)))
    assert all(instance is instances[0] for instance in instances)
    assert constructions == ["BAAI/bge-small-en-v1.5"]


@pytest.mark.model_integration
def test_real_embeddings_match_shared_model(test_app):
    client, app = test_app
    assert app.state.cache.model_status == "ready"
    texts = ["What is the capital of France?", "Name the capital city of France."]
    response = client.post(
        "/v1/embeddings", json={"model": "text-embedding-3-small", "input": texts}
    )
    assert response.status_code == 200
    actual = np.asarray([item["embedding"] for item in response.json()["data"]])
    expected = np.asarray(list(app.state.cache.embedding_model.embed(texts)))
    assert actual.shape == (2, 384)
    assert np.isfinite(actual).all()
    np.testing.assert_allclose(actual, expected, atol=1e-6, rtol=0)


@pytest.mark.model_integration
def test_real_semantic_cache_matches_paraphrase(test_app):
    import httpx

    client, app = test_app
    app.state.config.cache.semantic_models = ["openai/gpt-4o-mini"]
    app.state.cache.similarity_threshold = 0.89
    calls = []

    def upstream(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [{"message": {"role": "assistant", "content": "Paris."}}],
            },
        )

    async def get_client():
        return httpx.AsyncClient(transport=httpx.MockTransport(upstream))

    app.state.router.get_client = get_client

    def query(prompt):
        return client.post(
            "/v1/chat/completions",
            json={"temperature": 0, "messages": [{"role": "user", "content": prompt}]},
        )

    miss = query("What is the capital of France?")
    match = query("Name the capital city of France.")
    assert miss.headers["x-cache"] == "MISS"
    assert match.headers["x-cache-match"] == "semantic"
    assert match.json()["choices"][0]["message"]["content"] == "Paris."
    assert app.state.cache.similarity_threshold <= match.json()["sentinel_similarity"] < 1.0
    assert len(calls) == 1
    assert query("Name the capital city of Spain.").headers["x-cache"] == "MISS"
