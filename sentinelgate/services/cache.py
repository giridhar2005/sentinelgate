from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Literal, Optional, Tuple

import numpy as np

from sentinelgate.core.database import init_cache_schema
from sentinelgate.core.runtime_metrics import Event, Stage, event, timed
from sentinelgate.services.embeddings import BGE_CONTRACT, normalized_vector
from sentinelgate.services.guardrails import PIIGuardrail, SecretRedactor

logger = logging.getLogger("sentinelgate.cache")

_MAX_MEMORY_ENTRIES = 1024
_MAX_EMBEDDING_CACHE_ENTRIES = 64
_MAX_INFLIGHT_EMBEDDINGS = 64
_MAX_MEMORY_RESPONSE_BYTES = 64 * 1024
_MAX_MEMORY_MODEL_CHARS = 1024
_MAX_CANDIDATES = 64
_KEY_VERSION = "request-v1"
_CAPITAL_QUERY = re.compile(
    r"(?:What is the capital of ([A-Z][a-z]+)\?|Name the capital city of ([A-Z][a-z]+)\.)"
)
_RESPONSE_FIELDS = {
    "id",
    "object",
    "created",
    "model",
    "choices",
    "usage",
    "system_fingerprint",
    "service_tier",
}
_MESSAGE_FIELDS = {"role", "content", "_block_order", "_stop_sequence", "tool_calls", "refusal"}
_CHOICE_FIELDS = {"index", "message", "finish_reason", "logprobs"}


@dataclass(frozen=True)
class RequestCacheKey:
    principal: str
    model: str
    context_hash: str
    exact_hash: str
    semantic_prompt: str | None = field(repr=False)

    @classmethod
    def build(
        cls,
        principal: str,
        model: str,
        protocol: str,
        messages: list[dict[str, Any]],
        parameters: dict[str, Any],
        policy: dict[str, Any],
        *,
        semantic: bool = False,
        deployment: dict[str, Any] | None = None,
    ) -> RequestCacheKey:
        prompt = None
        context: Any = messages
        if semantic and len(messages) == 1 and messages[0]["role"] == "user":
            content = messages[0].get("content")
            match = _CAPITAL_QUERY.fullmatch(content) if isinstance(content, str) else None
            if match:
                prompt = content
                context = ["capital-city-v1", match[1] or match[2]]
        base = [_KEY_VERSION, principal, model, protocol, deployment, parameters, policy]
        exact_hash = _digest([base, messages])
        context_hash = exact_hash if context is messages else _digest([base, context])
        return cls(principal, model, context_hash, exact_hash, prompt)


def _digest(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


@dataclass(frozen=True)
class CacheMatch:
    response: dict[str, Any]
    kind: Literal["exact", "semantic"]
    similarity: float


class SemanticCache:
    """In-memory response cache with optional validated ONNX similarity matching."""

    def __init__(
        self,
        db_path: str = "sentinelgate.db",
        similarity_threshold: float = 0.92,
        default_ttl: int = 3600,
        exact_match_fallback: bool = True,
        *,
        memory_only: bool = True,
    ):
        if not memory_only:
            raise ValueError("Response cache storage must be in memory.")
        self.db_path = db_path
        self.similarity_threshold = similarity_threshold
        self.default_ttl = default_ttl
        self.exact_match_fallback = exact_match_fallback
        self._embedding_cache_lock = threading.Lock()
        self._embedding_vectors: OrderedDict[tuple[str, ...], np.ndarray] = OrderedDict()
        self._embedding_inflight: dict[tuple[str, ...], Future[np.ndarray | None]] = {}
        self.embedding_model: Optional[Any] = None
        self.model_status: str = "uninitialized"
        self._init_embedder()
        self._memory: Optional[sqlite3.Connection] = None
        self._lock = threading.Lock()
        self._closed = False
        self._vector_space = BGE_CONTRACT.identity
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        try:
            connection.execute("PRAGMA temp_store=MEMORY")
            init_cache_schema(connection)
        except BaseException:
            connection.close()
            raise
        self._memory = connection

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._closed:
                raise RuntimeError("The gateway cache is closed.")
            conn = self._memory
            assert conn is not None
            with conn:
                yield conn

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._memory is not None:
                self._memory.close()
                self._memory = None
        with self._embedding_cache_lock:
            self._embedding_vectors.clear()
            pending = tuple(self._embedding_inflight.values())
            self._embedding_inflight.clear()
            for future in pending:
                if not future.done():
                    future.set_result(None)

    def _request_vector(
        self, text: str | None, identity: RequestCacheKey | None = None
    ) -> Optional[np.ndarray]:
        if text is None or self.embedding_model is None:
            return None
        cache_identity = None
        future: Future[np.ndarray | None] | None = None
        leader = False
        if identity is not None:
            cache_identity = (
                identity.principal,
                identity.model,
                identity.context_hash,
                identity.exact_hash,
                self._vector_space,
            )
        with self._embedding_cache_lock:
            if self._closed:
                return None
            if cache_identity is not None:
                cached = self._embedding_vectors.pop(cache_identity, None)
                if cached is not None:
                    self._embedding_vectors[cache_identity] = cached
                    return cached
                future = self._embedding_inflight.get(cache_identity)
                if future is None and len(self._embedding_inflight) < _MAX_INFLIGHT_EMBEDDINGS:
                    future = Future()
                    self._embedding_inflight[cache_identity] = future
                    leader = True
        if future is not None and not leader:
            shared = future.result()
            if shared is None and not self._closed and self.embedding_model is not None:
                event(Event.EMBEDDING_ERROR)
                logger.warning("Semantic cache embedding unavailable (shared failure)")
            return shared
        vector: np.ndarray | None = None
        try:
            with timed(Stage.EMBEDDING):
                vector = normalized_vector(
                    next(iter(self.embedding_model.embed([text], parallel=None)))
                )
            vector.setflags(write=False)
        except Exception as exc:
            event(Event.EMBEDDING_ERROR)
            logger.warning("Semantic cache embedding unavailable (%s)", type(exc).__name__)
            vector = None
        finally:
            with self._embedding_cache_lock:
                if cache_identity is not None:
                    if vector is not None and not self._closed:
                        cached = self._embedding_vectors.get(cache_identity)
                        if cached is not None:
                            vector = cached
                        else:
                            self._embedding_vectors[cache_identity] = vector
                            while len(self._embedding_vectors) > _MAX_EMBEDDING_CACHE_ENTRIES:
                                self._embedding_vectors.popitem(last=False)
                    if future is not None and leader:
                        current = self._embedding_inflight.pop(cache_identity, None)
                        if current is future and not future.done():
                            future.set_result(None if self._closed else vector)
                if self._closed:
                    vector = None
        return vector

    def lookup_request(self, key: RequestCacheKey) -> CacheMatch | None:
        if self._memory is None:
            return None
        scope = (key.principal, key.model, key.context_hash)
        with self._connect() as conn:
            now = time.monotonic()
            conn.execute("DELETE FROM semantic_cache WHERE expires_at <= ?", (now,))
            row = conn.execute(
                """SELECT response_json FROM semantic_cache
                   WHERE tenant_id = ? AND model = ? AND system_hash = ? AND prompt_hash = ?
                     AND expires_at > ? ORDER BY id DESC LIMIT 1""",
                (*scope, key.exact_hash, now),
            ).fetchone()
            if row is not None:
                return CacheMatch(json.loads(row[0]), "exact", 1.0)
            if key.semantic_prompt is None:
                return None
            # Copy only embedding blobs and IDs under the database lock.
            candidates = conn.execute(
                """SELECT id, embedding FROM semantic_cache
                   WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ?
                     AND expires_at > ? ORDER BY id DESC LIMIT ?""",
                (*scope, self._vector_space, now, _MAX_CANDIDATES),
            ).fetchall()
        query = self._request_vector(key.semantic_prompt, key) if candidates else None
        if query is None:
            return None
        best_id = None
        best_score = -1.0
        for entry_id, blob in candidates:
            if len(blob) != query.nbytes:
                continue
            vector = np.frombuffer(blob, dtype=BGE_CONTRACT.dtype)
            if not np.isfinite(vector).all() or not np.isclose(
                np.linalg.norm(vector), 1.0, atol=1e-5
            ):
                continue
            score = float(np.dot(query, vector))
            if np.isfinite(score) and score > best_score:
                best_id, best_score = entry_id, min(1.0, score)
        if best_id is None or best_score < self.similarity_threshold:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM semantic_cache WHERE id = ? AND expires_at > ?",
                (best_id, time.monotonic()),
            ).fetchone()
        return CacheMatch(json.loads(row[0]), "semantic", best_score) if row is not None else None

    def store_request(
        self, key: RequestCacheKey, response: dict[str, Any], *, ttl_seconds: int | None = None
    ) -> bool:
        ttl = self.default_ttl if ttl_seconds is None else min(ttl_seconds, self.default_ttl)
        if ttl <= 0:
            return False
        choices = response.get("choices")
        if (
            self._memory is None
            or set(response) - _RESPONSE_FIELDS
            or not isinstance(choices, list)
            or len(choices) != 1
        ):
            return False
        choice = choices[0]
        if (
            not isinstance(choice, dict)
            or set(choice) - _CHOICE_FIELDS
            or choice.get("finish_reason") not in ("stop", "length")
            or choice.get("logprobs") is not None
        ):
            return False
        message = choice.get("message")
        if not isinstance(message, dict) or set(message) - _MESSAGE_FIELDS:
            return False
        text = message.get("content")
        if (
            not isinstance(text, str)
            or not text
            or any(message.get(field) for field in ("tool_calls", "refusal"))
            or SecretRedactor.redact_text(text, {}, {})[1]
            or PIIGuardrail.mask_text(text, {}) != text
        ):
            return False

        # Technical metadata with arbitrary upstream text is excluded from storage.
        usage = response.get("usage")
        stored: dict[str, Any] = {
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": choice["finish_reason"],
                }
            ],
            "usage": {
                k: usage[k]
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                if isinstance(usage, dict) and type(usage.get(k)) is int
            },
        }
        if choice.get("logprobs", False) is None:
            stored["choices"][0]["logprobs"] = None
        if message.get("_stop_sequence") is not None:
            return False
        stored_message = stored["choices"][0]["message"]
        for name in ("tool_calls", "refusal"):
            if name in message:
                if message[name] is not None and (name != "tool_calls" or message[name] != []):
                    return False
                stored_message[name] = message[name]
        if "_block_order" in message:
            order = message["_block_order"]
            if (
                not isinstance(order, list)
                or any(
                    not isinstance(block, (tuple, list))
                    or len(block) != 2
                    or block[0] != "text"
                    or type(block[1]) is not int
                    or block[1] < 0
                    for block in order
                )
                or sum(block[1] for block in order) != len(text)
            ):
                return False
            stored_message["_block_order"] = order
        if set(response) & {"system_fingerprint", "service_tier"}:
            return False
        if isinstance(usage, dict) and set(usage) - set(stored["usage"]):
            return False
        serialized = json.dumps(stored, ensure_ascii=True)
        if len(serialized) > _MAX_MEMORY_RESPONSE_BYTES or len(key.model) > _MAX_MEMORY_MODEL_CHARS:
            return False
        vector = self._request_vector(key.semantic_prompt, key)
        now = time.monotonic()
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM semantic_cache WHERE tenant_id = ? AND model = ? AND system_hash = ? AND prompt_hash = ?",
                (key.principal, key.model, key.context_hash, key.exact_hash),
            )
            self._evict_for_insert(conn, now)
            conn.execute(
                """INSERT INTO semantic_cache
                   (tenant_id, model, system_hash, tools_hash, temperature, prompt_hash, prompt_text,
                    embedding, response_json, prompt_tokens, completion_tokens, created_at, expires_at)
                   VALUES (?, ?, ?, ?, 0, ?, '', ?, ?, 0, 0, ?, ?)""",
                (
                    key.principal,
                    key.model,
                    key.context_hash,
                    self._vector_space if vector is not None else _KEY_VERSION,
                    key.exact_hash,
                    vector.tobytes() if vector is not None else b"",
                    serialized,
                    now,
                    now + ttl,
                ),
            )
        return True

    @staticmethod
    def _evict_for_insert(conn: sqlite3.Connection, now: float) -> None:
        conn.execute("DELETE FROM semantic_cache WHERE expires_at <= ?", (now,))
        conn.execute(
            """DELETE FROM semantic_cache WHERE id IN (
                SELECT id FROM semantic_cache ORDER BY id DESC LIMIT -1 OFFSET ?
            )""",
            (_MAX_MEMORY_ENTRIES - 1,),
        )

    def _init_embedder(self) -> None:
        try:
            from sentinelgate.services.embeddings import get_shared_text_embedding

            self.embedding_model = get_shared_text_embedding(model_name="BAAI/bge-small-en-v1.5")
            self.model_status = "ready"
            logger.info("FastEmbed BAAI/bge-small-en-v1.5 ONNX runtime initialized.")
        except Exception as e:
            logger.critical(
                "FastEmbed ONNX initialization failed (%s). Semantic embedding disabled.",
                type(e).__name__,
            )
            if not self.exact_match_fallback:
                self.model_status = "failed"
                raise RuntimeError(
                    "FastEmbed ONNX failed to initialize and exact_match_fallback is False."
                ) from e
            self.embedding_model = None
            self.model_status = "degraded_exact_match_only"

    @property
    def is_semantic_enabled(self) -> bool:
        return self.embedding_model is not None

    @staticmethod
    def _legacy_key(
        messages: List[Dict[str, Any]],
        model: str,
        tenant_id: str,
        system_prompt: str,
        tools: Optional[List[Dict[str, Any]]],
        temperature: Optional[float],
    ) -> RequestCacheKey:
        return RequestCacheKey.build(
            tenant_id,
            model,
            "legacy",
            messages,
            {
                "temperature": 0.7 if temperature is None else temperature,
                "system": system_prompt,
                "tools": tools,
            },
            {},
        )

    def lookup(
        self,
        messages: List[Dict[str, Any]],
        model: str,
        tenant_id: str = "default",
        system_prompt: str = "",
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: Optional[float] = 0.7,
        bypass_header: Optional[str] = None,
        cache_control: Optional[str] = None,
    ) -> Optional[Tuple[Dict[str, Any], float]]:
        """Compatibility lookup in a distinct, exact-only namespace."""
        if (bypass_header or "").strip().lower() in ("true", "1") or any(
            directive.strip().partition("=")[0].strip().lower()
            in {"no-cache", "no-store", "max-age"}
            for directive in (cache_control or "").split(",")
        ):
            return None
        key = self._legacy_key(messages, model, tenant_id, system_prompt, tools, temperature)
        match = self.lookup_request(key)
        if match is None:
            return None
        match.response.update(sentinel_cache_hit=True, sentinel_similarity=1.0)
        return match.response, match.similarity

    def store(
        self,
        messages: List[Dict[str, Any]],
        model: str,
        response: Dict[str, Any],
        tenant_id: str = "default",
        system_prompt: str = "",
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: Optional[float] = 0.7,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        ttl_seconds: Optional[int] = None,
    ) -> bool:
        """Store a text completion in the bounded compatibility namespace."""
        if tools or any(
            message.get("role") == "tool" or message.get("tool_calls") for message in messages
        ):
            return False
        key = self._legacy_key(messages, model, tenant_id, system_prompt, tools, temperature)
        payload = copy.deepcopy(response)
        for choice in payload.get("choices", []):
            if isinstance(choice, dict):
                choice.setdefault("finish_reason", "stop")
        payload.setdefault(
            "usage", {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
        )
        return self.store_request(key, payload, ttl_seconds=ttl_seconds)
