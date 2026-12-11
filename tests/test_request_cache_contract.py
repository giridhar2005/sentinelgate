from __future__ import annotations

import asyncio
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock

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


def observe_future_waiters(monkeypatch, expected):
    base_future = cache_module.Future
    waiter_count = 0
    waiter_lock = Lock()
    all_waiting = Event()

    class ObservedFuture(base_future):
        def result(self, timeout=None):
            nonlocal waiter_count
            with waiter_lock:
                waiter_count += 1
                if waiter_count >= expected:
                    all_waiting.set()
            return super().result(timeout)

    monkeypatch.setattr(cache_module, "Future", ObservedFuture)
    return all_waiting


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


def test_request_key_reuses_identical_digest_without_changing_identity(monkeypatch):
    original_digest = cache_module._digest
    digest_calls = []

    def counted_digest(value):
        digest_calls.append(value)
        return original_digest(value)

    monkeypatch.setattr(cache_module, "_digest", counted_digest)
    messages = [{"role": "user", "content": "A longer non-semantic prompt."}]
    plain = RequestCacheKey.build("a", "provider/model", "openai", messages, {}, {})
    assert plain.context_hash == plain.exact_hash
    assert len(digest_calls) == 1

    digest_calls.clear()
    semantic_messages = [{"role": "user", "content": "Name the capital city of France."}]
    semantic = RequestCacheKey.build(
        "a", "openai/mock-model", "openai", semantic_messages, {}, {}, semantic=True
    )
    assert semantic.semantic_prompt == semantic_messages[0]["content"]
    assert semantic.context_hash == original_digest(
        [
            ["request-v1", "a", "openai/mock-model", "openai", None, {}, {}],
            ["capital-city-v1", "France"],
        ]
    )
    assert semantic.exact_hash == original_digest(
        [
            ["request-v1", "a", "openai/mock-model", "openai", None, {}, {}],
            semantic_messages,
        ]
    )
    assert len(digest_calls) == 2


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


def test_ttl_expiration_uses_monotonic_time_despite_wall_clock_jump(monkeypatch):
    cache = SemanticCache(memory_only=True, default_ttl=2)
    monotonic = [10.0]
    monkeypatch.setattr(cache_module.time, "monotonic", lambda: monotonic[0])
    monkeypatch.setattr(cache_module.time, "time", lambda: 10**12)
    key = request_key("clock-jump fixture")
    try:
        assert cache.store_request(key, completion("fresh"))
        monotonic[0] = 11.999
        assert cache.lookup_request(key) is not None
        monotonic[0] = 12.0
        assert cache.lookup_request(key) is None
    finally:
        cache.close()


def test_concurrent_duplicate_publication_is_atomic_and_leaves_one_entry():
    cache = SemanticCache(memory_only=True)
    key = request_key("What is the capital of France?", semantic=True)
    barrier = Barrier(8)
    payloads = [completion(f"complete response {index}") for index in range(8)]

    def publish(index):
        barrier.wait(timeout=5)
        return cache.store_request(key, payloads[index])

    try:
        with ThreadPoolExecutor(max_workers=8) as workers:
            assert all(workers.map(publish, range(8)))
        with cache._connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM semantic_cache").fetchone()[0] == 1
        match = cache.lookup_request(key)
        assert match is not None and match.kind == "exact"
        content = match.response["choices"][0]["message"]["content"]
        assert content in {payload["choices"][0]["message"]["content"] for payload in payloads}
    finally:
        cache.close()


def test_store_failure_rolls_back_duplicate_deletion_and_preserves_published_value():
    cache = SemanticCache(memory_only=True)
    key = request_key("rollback identity")
    assert cache.store_request(key, completion("published value"))
    try:
        with cache._connect() as connection:
            connection.execute(
                "CREATE TRIGGER reject_cache_insert BEFORE INSERT ON semantic_cache "
                "BEGIN SELECT RAISE(ABORT, 'injected write failure'); END"
            )
        with pytest.raises(sqlite3.IntegrityError, match="injected write failure"):
            cache.store_request(key, completion("replacement value"))
        match = cache.lookup_request(key)
        assert match is not None
        assert match.response["choices"][0]["message"]["content"] == "published value"
        with cache._connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM semantic_cache").fetchone()[0] == 1
    finally:
        cache.close()


def test_cache_restart_starts_empty_and_never_persists_to_the_configured_path(tmp_path):
    cache_path = tmp_path / "must-remain-memory-only.sqlite"
    key = request_key("restart boundary")
    first = SemanticCache(db_path=str(cache_path), memory_only=True)
    try:
        assert first.store_request(key, completion("before restart"))
        assert first.lookup_request(key) is not None
    finally:
        first.close()
    second = SemanticCache(db_path=str(cache_path), memory_only=True)
    try:
        assert second.lookup_request(key) is None
        assert not cache_path.exists()
    finally:
        second.close()


def test_embedding_memo_identity_includes_model_context_and_vector_space():
    cache = SemanticCache(memory_only=True)

    class CountingEmbedder:
        def __init__(self):
            self.calls = 0

        def embed(self, texts, **kwargs):
            self.calls += 1
            yield np.ones(384, dtype=np.float32)

    embedder = CountingEmbedder()
    cache.embedding_model = embedder
    base = request_key("Name the capital city of France.", semantic=True)
    other_model = request_key(
        "Name the capital city of France.", model="openai/other-model", semantic=True
    )
    other_context = RequestCacheKey.build(
        "a",
        "openai/model",
        "different-protocol",
        [{"role": "user", "content": "Name the capital city of France."}],
        {},
        {},
        semantic=True,
    )
    try:
        assert cache._request_vector(base.semantic_prompt, base) is not None
        assert cache._request_vector(other_model.semantic_prompt, other_model) is not None
        assert cache._request_vector(other_context.semantic_prompt, other_context) is not None
        cache._vector_space = f"{cache._vector_space}:incompatible-test-space"
        assert cache._request_vector(base.semantic_prompt, base) is not None
        assert embedder.calls == 4
        assert len(cache._embedding_vectors) == 4
    finally:
        cache.close()


@pytest.mark.asyncio
async def test_bounded_worker_threads_limit_distinct_embedding_bypass(monkeypatch):
    from sentinelgate.core.runtime import BoundedWorkers

    cache = SemanticCache(memory_only=True)
    monkeypatch.setattr(cache_module, "_MAX_INFLIGHT_EMBEDDINGS", 1)
    started = 0
    peak = 0
    started_lock = Lock()
    both_started = Event()
    release = Event()

    class SlowEmbedder:
        def embed(self, texts, **kwargs):
            nonlocal started, peak
            with started_lock:
                started += 1
                peak = max(peak, started)
                if started == 2:
                    both_started.set()
            assert release.wait(5)
            try:
                yield np.ones(384, dtype=np.float32)
            finally:
                with started_lock:
                    started -= 1

    cache.embedding_model = SlowEmbedder()
    france = request_key("Name the capital city of France.", semantic=True)
    spain = request_key("Name the capital city of Spain.", semantic=True)
    workers = BoundedWorkers(workers=2, capacity=2)
    try:
        first = asyncio.create_task(
            workers.run(cache._request_vector, france.semantic_prompt, france)
        )
        second = asyncio.create_task(
            workers.run(cache._request_vector, spain.semantic_prompt, spain)
        )
        assert await asyncio.to_thread(both_started.wait, 3)
        assert peak == 2  # map capacity is not a total-work semaphore
        release.set()
        assert all(value is not None for value in await asyncio.gather(first, second))
        assert workers.active == 0
    finally:
        release.set()
        await workers.close()
        cache.close()


@pytest.mark.asyncio
async def test_cancelled_embedding_waiter_does_not_cancel_leader_or_leak(monkeypatch):
    from sentinelgate.core.runtime import BoundedWorkers

    cache = SemanticCache(memory_only=True)
    embedding_started = Event()
    release_embedding = Event()
    follower_waiting = observe_future_waiters(monkeypatch, 1)

    class HeldEmbedder:
        def embed(self, texts, **kwargs):
            embedding_started.set()
            assert release_embedding.wait(5)
            yield np.ones(384, dtype=np.float32)

    cache.embedding_model = HeldEmbedder()
    key = request_key("Name the capital city of France.", semantic=True)
    workers = BoundedWorkers(workers=2, capacity=2)
    try:
        leader = asyncio.create_task(workers.run(cache._request_vector, key.semantic_prompt, key))
        assert await asyncio.to_thread(embedding_started.wait, 3)
        waiter = asyncio.create_task(workers.run(cache._request_vector, key.semantic_prompt, key))
        assert await asyncio.to_thread(follower_waiting.wait, 3)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        # Cancellation leaves the worker-owned waiter alive until the shared
        # computation resolves; the leader still publishes one immutable vector.
        assert workers.active == 2
        release_embedding.set()
        result = await leader
        assert result is not None and not result.flags.writeable
        deadline = time.monotonic() + 2
        while workers.active and time.monotonic() < deadline:
            await asyncio.sleep(0.001)
        assert workers.active == 0
        assert cache._embedding_inflight == {}
        assert len(cache._embedding_vectors) == 1
    finally:
        release_embedding.set()
        await workers.close()
        cache.close()


def test_expired_candidate_removed_during_vector_scoring_is_not_reused():
    cache = SemanticCache(memory_only=True)
    scoring_started = Event()
    release_scoring = Event()

    class DelayedEmbedder:
        def __init__(self):
            self.calls = 0

        def embed(self, texts, **kwargs):
            self.calls += 1
            if self.calls == 2:
                scoring_started.set()
                assert release_scoring.wait(5)
            yield np.ones(384, dtype=np.float32)

    embedder = DelayedEmbedder()
    cache.embedding_model = embedder
    stored = request_key("What is the capital of France?", semantic=True)
    queried = request_key("Name the capital city of France.", semantic=True)
    assert cache.store_request(stored, completion("stale candidate"))
    try:
        with ThreadPoolExecutor(max_workers=1) as workers:
            pending = workers.submit(cache.lookup_request, queried)
            assert scoring_started.wait(3)
            with cache._connect() as connection:
                connection.execute(
                    "DELETE FROM semantic_cache WHERE prompt_hash = ?", (stored.exact_hash,)
                )
            release_scoring.set()
            assert pending.result(timeout=3) is None
        # The query embedding is memoized, but with no live candidate it cannot
        # make the previously deleted response reusable again.
        assert cache.lookup_request(queried) is None
        assert embedder.calls == 2
    finally:
        release_scoring.set()
        cache.close()


def test_response_storage_enforces_byte_limit_for_large_payloads():
    cache = SemanticCache(memory_only=True)
    key = request_key("bounded large response")
    try:
        assert cache.store_request(key, completion("x" * 60_000))
        assert not cache.store_request(key, completion("x" * 70_000))
        with cache._connect() as connection:
            stored_bytes = connection.execute(
                "SELECT length(response_json) FROM semantic_cache"
            ).fetchone()[0]
        assert stored_bytes <= cache_module._MAX_MEMORY_RESPONSE_BYTES
        assert cache.lookup_request(key) is not None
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


def test_concurrent_cold_embedding_requests_are_single_flight(monkeypatch):
    cache = SemanticCache(memory_only=True)
    started = Event()
    release = Event()
    all_waiting = observe_future_waiters(monkeypatch, 7)
    calls_lock = Lock()

    class SlowEmbedder:
        def __init__(self):
            self.calls = 0

        def embed(self, texts, **kwargs):
            with calls_lock:
                self.calls += 1
            started.set()
            assert release.wait(5)
            yield np.arange(384, dtype=np.float32)

    embedder = SlowEmbedder()
    cache.embedding_model = embedder
    key = request_key("Name the capital city of France.", semantic=True)
    barrier = Barrier(8)

    def calculate(_):
        barrier.wait(timeout=5)
        return cache._request_vector(key.semantic_prompt, key)

    try:
        with ThreadPoolExecutor(max_workers=8) as workers:
            pending = [workers.submit(calculate, index) for index in range(8)]
            assert started.wait(3)
            assert all_waiting.wait(3)
            assert embedder.calls == 1
            release.set()
            results = [future.result(timeout=3) for future in pending]
        assert all(result is results[0] for result in results)
        assert results[0] is not None and not results[0].flags.writeable
        assert cache._embedding_inflight == {}
    finally:
        release.set()
        cache.close()


def test_single_flight_failure_releases_waiters_and_allows_retry(monkeypatch):
    cache = SemanticCache(memory_only=True)
    release = Event()
    all_waiting = observe_future_waiters(monkeypatch, 5)
    calls_lock = Lock()

    class FirstCallFails:
        def __init__(self):
            self.calls = 0

        def embed(self, texts, **kwargs):
            with calls_lock:
                self.calls += 1
                call = self.calls
            assert release.wait(5)
            if call == 1:
                raise RuntimeError("controlled embedding failure")
            yield np.ones(384, dtype=np.float32)

    embedder = FirstCallFails()
    cache.embedding_model = embedder
    key = request_key("Name the capital city of France.", semantic=True)
    barrier = Barrier(6)

    def calculate(_):
        barrier.wait(timeout=5)
        return cache._request_vector(key.semantic_prompt, key)

    try:
        with ThreadPoolExecutor(max_workers=6) as workers:
            pending = [workers.submit(calculate, index) for index in range(6)]
            assert all_waiting.wait(3)
            release.set()
            failed = [future.result(timeout=3) for future in pending]
        assert failed == [None] * 6
        assert embedder.calls == 1
        assert cache._embedding_inflight == {}
        retry = cache._request_vector(key.semantic_prompt, key)
        assert retry is not None
        assert embedder.calls == 2
        assert cache._embedding_inflight == {}
    finally:
        release.set()
        cache.close()


def test_single_flight_capacity_is_bounded_and_distinct_keys_can_progress(monkeypatch):
    monkeypatch.setattr(cache_module, "_MAX_INFLIGHT_EMBEDDINGS", 1)
    cache = SemanticCache(memory_only=True)
    started = 0
    started_lock = Lock()
    both_started = Event()

    class BlockingEmbedder:
        def embed(self, texts, **kwargs):
            nonlocal started
            with started_lock:
                started += 1
                if started == 2:
                    both_started.set()
            assert both_started.wait(3)
            yield np.ones(384, dtype=np.float32)

    cache.embedding_model = BlockingEmbedder()
    france = request_key("Name the capital city of France.", semantic=True)
    spain = request_key("Name the capital city of Spain.", semantic=True)
    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(cache._request_vector, france.semantic_prompt, france)
            deadline = time.monotonic() + 2
            while not cache._embedding_inflight and time.monotonic() < deadline:
                time.sleep(0.001)
            second = workers.submit(cache._request_vector, spain.semantic_prompt, spain)
            assert first.result(timeout=5) is not None
            assert second.result(timeout=5) is not None
        assert started == 2
        assert len(cache._embedding_inflight) == 0
    finally:
        cache.close()


def test_close_wakes_single_flight_waiters_and_prevents_late_memo_publication(monkeypatch):
    cache = SemanticCache(memory_only=True)
    embedding_started = Event()
    release_embedding = Event()
    follower_waiting = observe_future_waiters(monkeypatch, 1)

    class HeldEmbedder:
        def embed(self, texts, **kwargs):
            embedding_started.set()
            assert release_embedding.wait(5)
            yield np.ones(384, dtype=np.float32)

    cache.embedding_model = HeldEmbedder()
    key = request_key("Name the capital city of France.", semantic=True)
    with ThreadPoolExecutor(max_workers=2) as workers:
        leader = workers.submit(cache._request_vector, key.semantic_prompt, key)
        assert embedding_started.wait(3)
        follower = workers.submit(cache._request_vector, key.semantic_prompt, key)
        assert follower_waiting.wait(3)
        try:
            with ThreadPoolExecutor(max_workers=2) as closers:
                list(closers.map(lambda _: cache.close(), range(2)))
            assert follower.result(timeout=2) is None
        finally:
            release_embedding.set()
        assert leader.result(timeout=3) is None
    assert cache._embedding_vectors == {}
    assert cache._embedding_inflight == {}
    assert cache._request_vector(key.semantic_prompt) is None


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


def test_cached_response_is_not_available_before_authentication(upstream):
    query, calls, _ = upstream
    seeded = query()
    assert seeded.status_code == 200
    assert seeded.headers["x-cache"] == "MISS"
    assert len(calls) == 1

    unauthenticated = query(headers={"Authorization": ""})
    assert unauthenticated.status_code == 401
    assert "x-cache" not in unauthenticated.headers
    assert len(calls) == 1

    authenticated = query()
    assert authenticated.status_code == 200
    assert authenticated.headers["x-cache-match"] == "exact"
    assert (
        authenticated.json()["choices"][0]["message"]["content"]
        == seeded.json()["choices"][0]["message"]["content"]
    )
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
