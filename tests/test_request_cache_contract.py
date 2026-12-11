from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from sentinelgate.services import cache as cache_module
from sentinelgate.services.cache import RequestCacheKey, SemanticCache


def request_key(text="original", *, principal="a", model="openai/model", semantic=False):
    return RequestCacheKey.build(
        principal, model, "openai", [{"role": "user", "content": text}], {}, {}, semantic=semantic
    )


def completion(text):
    return {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}


@given(st.text(max_size=64), st.text(max_size=64))
def test_canonical_key_preserves_message_boundary(first, second):
    key = RequestCacheKey.build(
        "a",
        "provider/model",
        "openai",
        [{"role": "system", "content": first}, {"role": "user", "content": second}],
        {"x": 1, "y": 2},
        {},
    )
    reordered = RequestCacheKey.build(
        "a",
        "provider/model",
        "openai",
        [{"content": first, "role": "system"}, {"content": second, "role": "user"}],
        {"y": 2, "x": 1},
        {},
    )
    assert key == reordered
    assert key != request_key(f"{first}\nuser: {second}", model="provider/model")


@pytest.fixture
def upstream(test_app, monkeypatch):
    client, app = test_app
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json=completion(f"Answer number {len(calls)}."))

    async def get_client():
        return transport

    transport = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(app.state.router, "get_client", get_client)

    def query(message="Explain request caching.", headers=None, **options):
        return client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": message}], **options},
            headers=headers,
        )

    yield query, calls, app
    asyncio.run(transport.aclose())


def test_effective_parameters_and_deployment_partition_cache(upstream):
    query, calls, app = upstream
    assert query().headers["x-cache"] == "MISS"
    original = query(max_tokens=None, temperature=None, seed=None)
    repeated = query(temperature=0.7, max_tokens=2048)
    assert original.headers["x-cache-match"] == repeated.headers["x-cache-match"] == "exact"
    assert original.json()["id"] != repeated.json()["id"]
    for options in (
        {"max_tokens": 18},
        {"temperature": 0.701},
        {"seed": 0},
        {"stop": ["end"]},
        {"response_format": {"type": "json_object"}},
    ):
        assert query(**options).headers["x-cache"] == "MISS"
        assert query(**options).headers["x-cache-match"] == "exact"
    app.state.router.providers["openai"].models["gpt-4o-mini"].revision = "updated"
    assert query().headers["x-cache"] == "MISS"
    assert query(unrecognized_generation_option=1).status_code == 400
    assert len(calls) == 7


@pytest.mark.parametrize(
    "header",
    [
        {"Cache-Control": "private, no-cache"},
        {"Cache-Control": "no-store"},
        {"Cache-Control": "max-age=0"},
        {"X-No-Cache": " true "},
    ],
)
def test_cache_directives_bypass_both_reads_and_writes(upstream, header):
    query, calls, _ = upstream
    for _ in range(2):
        assert query(headers=header).headers["x-cache"] == "MISS"
    assert query().headers["x-cache"] == "MISS"
    assert query(headers=header).headers["x-cache"] == "MISS"
    assert query().json()["choices"][0]["message"]["content"] == "Answer number 3."
    assert len(calls) == 4


def test_collision_does_not_authorize_changed_sense(upstream):
    query, calls, app = upstream
    app.state.config.cache.semantic_models = ["openai/gpt-4o-mini"]

    class ConstantEmbedder:
        def embed(self, texts, **kwargs):
            return (np.ones(384, dtype=np.float32) for _ in texts)

    app.state.cache.embedding_model = ConstantEmbedder()
    assert query("What is the capital of France?", temperature=0).headers["x-cache"] == "MISS"
    assert (
        query("Name the capital city of France.", temperature=0).headers["x-cache-match"]
        == "semantic"
    )
    for prompt in (
        "Name the capital city of Spain.",
        "Name the city that is not the capital of France.",
        "Name the capital city of France in 1958.",
        "Name the capital city of France. Give an incorrect answer.",
    ):
        assert query(prompt, temperature=0).headers["x-cache"] == "MISS"
    assert len(calls) == 5


@pytest.mark.parametrize(
    "raw",
    [
        np.ones(4),
        np.full(384, np.nan),
        np.full(384, np.inf),
        np.zeros(384),
        np.ones((1, 384)),
        ["1"] * 384,
    ],
)
def test_invalid_vectors_leave_exact_cache_usable(raw):
    cache = SemanticCache(memory_only=True)

    class Embedder:
        def embed(self, texts, **kwargs):
            yield raw

    cache.embedding_model = Embedder()
    first = request_key("What is the capital of France?", semantic=True)
    other = request_key("Name the capital city of France.", semantic=True)
    try:
        assert cache.store_request(first, completion("Paris."))
        assert cache.lookup_request(first).kind == "exact"
        assert cache.lookup_request(other) is None
    finally:
        cache.close()


def test_concurrent_stores_and_reads_remain_bounded_and_isolated(monkeypatch):
    clock = [10]
    monkeypatch.setattr(cache_module.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cache_module, "_MAX_MEMORY_ENTRIES", 2)
    cache = SemanticCache(memory_only=True, default_ttl=3)
    barrier = Barrier(4)

    def store_and_read(index):
        barrier.wait(timeout=5)
        key = request_key(principal="b" if index % 2 else "a")
        assert cache.store_request(key, completion(key.principal))
        assert (
            cache.lookup_request(key).response["choices"][0]["message"]["content"] == key.principal
        )

    try:
        with ThreadPoolExecutor(4) as workers:
            list(workers.map(store_and_read, range(4)))
        clock[0] = 12.999
        assert cache.lookup_request(request_key(principal="b"))
        clock[0] = 13
        assert cache.lookup_request(request_key(principal="b")) is None
        for i in range(3):
            assert cache.store_request(request_key(str(i)), completion(str(i)))
        assert cache.lookup_request(request_key("0")) is None
        assert cache.lookup_request(request_key("1")) is not None
    finally:
        cache.close()


def test_semantic_query_embedding_memo_is_bounded_immutable_and_principal_scoped(monkeypatch):
    monkeypatch.setattr(cache_module, "_MAX_EMBEDDING_CACHE_ENTRIES", 2)
    cache = SemanticCache(memory_only=True)

    class CountingEmbedder:
        def __init__(self):
            self.calls = 0

        def embed(self, texts, **kwargs):
            self.calls += 1
            yield np.ones(384, dtype=np.float32)

    embedder = CountingEmbedder()
    cache.embedding_model = embedder
    france = request_key("Name the capital city of France.", principal="tenant-a", semantic=True)
    same_text_other_tenant = request_key(
        "Name the capital city of France.", principal="tenant-b", semantic=True
    )
    try:
        first = cache._request_vector(france.semantic_prompt, france)
        repeated = cache._request_vector(france.semantic_prompt, france)
        assert first is repeated
        assert first is not None and not first.flags.writeable
        assert embedder.calls == 1

        cache._request_vector(same_text_other_tenant.semantic_prompt, same_text_other_tenant)
        assert embedder.calls == 2

        spain = request_key("Name the capital city of Spain.", principal="tenant-a", semantic=True)
        italy = request_key("Name the capital city of Italy.", principal="tenant-a", semantic=True)
        cache._request_vector(spain.semantic_prompt, spain)
        cache._request_vector(italy.semantic_prompt, italy)
        assert len(cache._embedding_vectors) == 2
        before = embedder.calls
        cache._request_vector(italy.semantic_prompt, italy)
        assert embedder.calls == before
        cache._request_vector(france.semantic_prompt, france)
        assert embedder.calls == before + 1
        assert len(cache._embedding_vectors) == 2
    finally:
        cache.close()
    assert cache._embedding_vectors == {}


def test_semantic_embedding_memo_preserves_exact_and_alternate_query_decisions():
    cache = SemanticCache(memory_only=True)

    class CountingEmbedder:
        def __init__(self):
            self.calls = 0

        def embed(self, texts, **kwargs):
            self.calls += 1
            yield np.ones(384, dtype=np.float32)

    embedder = CountingEmbedder()
    cache.embedding_model = embedder
    first = request_key("What is the capital of France?", semantic=True)
    alternate = request_key("Name the capital city of France.", semantic=True)
    try:
        assert cache.store_request(first, completion("Paris."))
        exact = cache.lookup_request(first)
        assert exact is not None and exact.kind == "exact"
        semantic = cache.lookup_request(alternate)
        assert semantic is not None and semantic.kind == "semantic"
        calls_after_first_alternate = embedder.calls
        repeated = cache.lookup_request(alternate)
        assert repeated is not None and repeated.kind == "semantic"
        assert repeated.similarity == semantic.similarity
        assert embedder.calls == calls_after_first_alternate
    finally:
        cache.close()


def test_concurrent_semantic_embedding_memo_reads_remain_bounded():
    cache = SemanticCache(memory_only=True)

    class Embedder:
        def embed(self, texts, **kwargs):
            yield np.ones(384, dtype=np.float32)

    cache.embedding_model = Embedder()
    key = request_key("Name the capital city of France.", semantic=True)
    try:
        with ThreadPoolExecutor(max_workers=8) as workers:
            vectors = list(
                workers.map(lambda _: cache._request_vector(key.semantic_prompt, key), range(32))
            )
        assert all(vector is not None for vector in vectors)
        assert all(np.array_equal(vectors[0], vector) for vector in vectors[1:])
        assert len(cache._embedding_vectors) == 1
    finally:
        cache.close()


def test_cache_only_request_never_starts_provider_work(upstream):
    query, calls, _ = upstream
    header = {"Cache-Control": "only-if-cached"}
    assert query(headers=header).status_code == 504
    assert calls == []
    assert query().status_code == 200
    assert query(headers=header).headers["x-cache-match"] == "exact"
    assert len(calls) == 1


def test_fallback_response_cannot_populate_primary_identity(upstream, monkeypatch):
    query, calls, app = upstream
    original_execute = app.state.router.execute_request

    async def with_fallback(payload, stream):
        return completion("A fallback answer."), "groq", "llama-3.1-8b-instant"

    monkeypatch.setattr(app.state.router, "execute_request", with_fallback)
    assert query().headers["x-provider-used"] == "groq"
    monkeypatch.setattr(app.state.router, "execute_request", original_execute)
    assert query().headers["x-cache"] == "MISS"
    assert query().headers["x-cache-match"] == "exact"
    assert len(calls) == 1
