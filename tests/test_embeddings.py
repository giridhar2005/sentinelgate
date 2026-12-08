from __future__ import annotations

import pytest


def test_embeddings_single_input(test_app):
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


def test_embeddings_batch_input(test_app):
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
    import fastembed

    from sentinelgate.services.embeddings import get_shared_text_embedding

    constructions = []

    class TestEmbedding:
        def __init__(self, model_name):
            constructions.append(model_name)

    monkeypatch.setattr(fastembed, "TextEmbedding", TestEmbedding)
    first = get_shared_text_embedding("BAAI/bge-small-en-v1.5")
    second = get_shared_text_embedding("BAAI/bge-small-en-v1.5")
    assert first is second
    assert constructions == ["BAAI/bge-small-en-v1.5"]


@pytest.mark.model_integration
def test_real_embeddings_match_shared_model(test_app):
    import numpy as np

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
    _, app = test_app
    cache = app.state.cache
    assert cache.is_semantic_enabled
    original = [{"role": "user", "content": "What is the capital of France?"}]
    paraphrase = [{"role": "user", "content": "Name the capital city of France."}]
    unrelated = [{"role": "user", "content": "How do I change a bicycle tire?"}]
    assert cache.store(original, "example-model", {"id": "france"})
    match = cache.lookup(paraphrase, "example-model")
    assert match is not None
    response, similarity = match
    assert response["id"] == "france"
    assert cache.similarity_threshold <= similarity < 1.0
    assert cache.lookup(unrelated, "example-model") is None
