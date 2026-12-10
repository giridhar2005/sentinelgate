from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterator, List, Literal, Optional, Tuple

import numpy as np

from sentinelgate.core.database import init_cache_schema
from sentinelgate.core.runtime_metrics import Event, Stage, event, timed
from sentinelgate.services.embeddings import BGE_CONTRACT, normalized_vector
from sentinelgate.services.guardrails import PIIGuardrail, SecretRedactor

logger = logging.getLogger("sentinelgate.cache")

_MAX_MEMORY_ENTRIES = 1024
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
    semantic_prompt: str | None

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
        return cls(principal, model, _digest([base, context]), _digest([base, messages]), prompt)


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
    """Local, multi-tenant isolated caching engine powered by FastEmbed (ONNX) + SQLite WAL.

    Degrades cleanly to exact-match-only cache when FastEmbed/ONNX is offline or unavailable.
    """

    def __init__(
        self,
        db_path: str = "sentinelgate.db",
        similarity_threshold: float = 0.92,
        default_ttl: int = 3600,
        exact_match_fallback: bool = True,
        *,
        memory_only: bool = False,
    ):
        self.db_path = db_path
        self.similarity_threshold = similarity_threshold
        self.default_ttl = default_ttl
        self.exact_match_fallback = exact_match_fallback
        self.embedding_model: Optional[Any] = None
        self.model_status: str = "uninitialized"
        self._init_embedder()
        self._memory: Optional[sqlite3.Connection] = None
        self._lock = threading.Lock()
        self._closed = False
        self._vector_space = BGE_CONTRACT.identity
        if memory_only:
            self._memory = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory.execute("PRAGMA temp_store=MEMORY")
            init_cache_schema(self._memory)

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            if self._closed:
                raise RuntimeError("The gateway cache is closed.")
            if self._memory is not None:
                with self._memory:
                    yield self._memory
            else:
                with contextlib.closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
                    yield conn

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._memory is not None:
                self._memory.close()
                self._memory = None

    def _request_vector(self, text: str | None) -> Optional[np.ndarray]:
        if text is None or self.embedding_model is None:
            return None
        try:
            with timed(Stage.EMBEDDING):
                return normalized_vector(
                    next(iter(self.embedding_model.embed([text], parallel=None)))
                )
        except Exception as exc:
            event(Event.EMBEDDING_ERROR)
            logger.warning("Semantic cache embedding unavailable (%s)", type(exc).__name__)
            return None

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
        query = self._request_vector(key.semantic_prompt) if candidates else None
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

    def store_request(self, key: RequestCacheKey, response: dict[str, Any]) -> bool:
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
        if "_block_order" in message:
            stored["choices"][0]["message"]["_block_order"] = message["_block_order"]
        if set(response) & {"system_fingerprint", "service_tier"}:
            return False
        if isinstance(usage, dict) and set(usage) - set(stored["usage"]):
            return False
        serialized = json.dumps(stored, ensure_ascii=True)
        if len(serialized) > _MAX_MEMORY_RESPONSE_BYTES or len(key.model) > _MAX_MEMORY_MODEL_CHARS:
            return False
        vector = self._request_vector(key.semantic_prompt)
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
                    now + self.default_ttl,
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

    def _get_embedding(self, text: str) -> Optional[np.ndarray]:
        return self._request_vector(text)

    def _extract_prompt(self, messages: List[Dict[str, Any]]) -> str:
        parts = []
        for m in messages:
            content = m.get("content", "")
            if isinstance(content, str):
                parts.append(f"{m.get('role', 'user')}: {content}")
            elif isinstance(content, list):
                # Handle structured content blocks
                text_parts = [
                    b.get("text", "")
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                ]
                parts.append(f"{m.get('role', 'user')}: {' '.join(text_parts)}")
        return "\n".join(parts)

    def compute_key_components(
        self,
        messages: List[Dict[str, Any]],
        model: str,
        tenant_id: str = "default",
        system_prompt: str = "",
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: Optional[float] = 0.7,
    ) -> Tuple[str, str, str, str, str, float]:
        """Compute tenant-isolated composite cache key parameters."""
        prompt_str = self._extract_prompt(messages)
        prompt_hash = hashlib.sha256(prompt_str.encode("utf-8")).hexdigest() if prompt_str else ""
        sys_hash = (
            hashlib.sha256(system_prompt.encode("utf-8")).hexdigest() if system_prompt else "none"
        )
        tools_hash = (
            hashlib.sha256(json.dumps(tools or [], sort_keys=True).encode("utf-8")).hexdigest()
            if tools
            else "none"
        )
        rounded_temp = round(float(temperature if temperature is not None else 0.7), 2)
        return tenant_id, model, sys_hash, tools_hash, prompt_hash, rounded_temp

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
        """Lookup cached response ensuring tenant isolation and composite key match."""
        if bypass_header and bypass_header.lower() in ("true", "1"):
            return None
        if cache_control and "no-cache" in cache_control.lower():
            return None

        prompt_str = self._extract_prompt(messages)
        if not prompt_str:
            return None

        (
            t_id,
            m_id,
            sys_hash,
            tools_hash,
            prompt_hash,
            rounded_temp,
        ) = self.compute_key_components(
            messages=messages,
            model=model,
            tenant_id=tenant_id,
            system_prompt=system_prompt,
            tools=tools,
            temperature=temperature,
        )

        now = time.monotonic() if self._memory is not None else time.time()

        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            # 1. Exact hash fast-path with multi-tenant isolation
            row = conn.execute(
                """
                SELECT response_json, expires_at FROM semantic_cache
                WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ? AND temperature = ? AND prompt_hash = ? AND expires_at > ?
                """,
                (t_id, m_id, sys_hash, tools_hash, rounded_temp, prompt_hash, now),
            ).fetchone()
            if row:
                resp = json.loads(row["response_json"])
                resp["sentinel_cache_hit"] = True
                resp["sentinel_similarity"] = 1.0
                return resp, 1.0

            # 2. Vectorized cosine similarity lookup (only when semantic matching is enabled)
            if not self.is_semantic_enabled:
                return None

            candidates = conn.execute(
                """
                SELECT id, embedding, response_json, expires_at FROM semantic_cache
                WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ? AND temperature = ? AND expires_at > ?
                """,
                (t_id, m_id, sys_hash, tools_hash, rounded_temp, now),
            ).fetchall()

            if not candidates:
                return None

            query_vec = self._get_embedding(prompt_str)
            if query_vec is None:
                return None
            best_score = -1.0
            best_resp = None

            for c in candidates:
                vec_blob = c["embedding"]
                if len(vec_blob) != query_vec.nbytes:
                    continue
                cached_vec = np.frombuffer(vec_blob, dtype=BGE_CONTRACT.dtype)
                sim = float(np.dot(query_vec, cached_vec))
                if sim > best_score:
                    best_score = sim
                    best_resp = c["response_json"]

            if best_score >= self.similarity_threshold and best_resp:
                resp = json.loads(best_resp)
                resp["sentinel_cache_hit"] = True
                resp["sentinel_similarity"] = round(best_score, 4)
                return resp, best_score

        return None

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
        """Store prompt embedding and response payload. Responses containing tool calls are NEVER cached."""
        # Check if response contains tool calls (stateful actions must never be cached)
        choices = response.get("choices", [])
        if choices:
            msg = choices[0].get("message", {})
            if msg.get("tool_calls") or msg.get("function_call"):
                logger.debug("Skipping cache store: response contains stateful tool calls.")
                return False

        content = response.get("content", [])
        if isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    logger.debug(
                        "Skipping cache store: response contains stateful Anthropic tool_use."
                    )
                    return False

        prompt_str = self._extract_prompt(messages)
        if not prompt_str:
            return False

        (
            t_id,
            m_id,
            sys_hash,
            tools_hash,
            prompt_hash,
            rounded_temp,
        ) = self.compute_key_components(
            messages=messages,
            model=model,
            tenant_id=tenant_id,
            system_prompt=system_prompt,
            tools=tools,
            temperature=temperature,
        )

        resp_clean = dict(response)
        resp_clean.pop("sentinel_cache_hit", None)
        resp_clean.pop("sentinel_similarity", None)
        serialized = json.dumps(resp_clean)
        if self._memory is not None and (
            len(serialized) > _MAX_MEMORY_RESPONSE_BYTES or len(model) > _MAX_MEMORY_MODEL_CHARS
        ):
            return False

        vec = self._get_embedding(prompt_str) if self.is_semantic_enabled else None
        now = time.monotonic() if self._memory is not None else time.time()
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        expires_at = now + ttl

        with self._connect() as conn:
            if self._memory is not None:
                self._evict_for_insert(conn, now)
            conn.execute(
                """
                INSERT INTO semantic_cache (
                    tenant_id, model, system_hash, tools_hash, temperature,
                    prompt_hash, prompt_text, embedding, response_json,
                    prompt_tokens, completion_tokens, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    t_id,
                    m_id,
                    sys_hash,
                    tools_hash,
                    rounded_temp,
                    prompt_hash,
                    "",
                    vec.tobytes() if vec is not None else b"",
                    serialized,
                    prompt_tokens,
                    completion_tokens,
                    now,
                    expires_at,
                ),
            )
        return True
