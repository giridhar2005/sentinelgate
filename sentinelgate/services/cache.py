from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from sentinelgate.core.database import managed_connection

logger = logging.getLogger("sentinelgate.cache")

_EMBEDDING_PREFIX = b"SGE1"  # BAAI/bge-small-en-v1.5, normalized little-endian float32
_EMBEDDING_DIM = 384
_SCAN_BATCH = 256
_MAX_RESPONSE_BYTES = 1024 * 1024


def cache_model_key(
    model: str,
    protocol: str,
    max_tokens: int,
    extra_payload: Optional[Dict[str, Any]] = None,
) -> str:
    """Partition cache entries by response-affecting request settings."""
    params = {
        "protocol": protocol,
        "max_tokens": max_tokens,
        "extra": {
            k: v
            for k, v in (extra_payload or {}).items()
            if k not in {"messages", "model", "tools", "stream", "temperature", "max_tokens"}
        },
    }
    serialized = json.dumps(params, sort_keys=True, separators=(",", ":"))
    return model + ":v3:" + hashlib.sha256(serialized.encode()).hexdigest()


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
        max_semantic_candidates: int = 4096,
    ):
        self.db_path = db_path
        self.similarity_threshold = similarity_threshold
        self.default_ttl = default_ttl
        self.exact_match_fallback = exact_match_fallback
        if not 1 <= max_semantic_candidates <= 100_000:
            raise ValueError("max_semantic_candidates must be between 1 and 100000")
        self.max_semantic_candidates = max_semantic_candidates
        self.embedding_model: Optional[Any] = None
        self.model_status: str = "uninitialized"
        self._init_embedder()

    def _init_embedder(self) -> None:
        try:
            from sentinelgate.services.embeddings import get_shared_text_embedding

            self.embedding_model = get_shared_text_embedding(model_name="BAAI/bge-small-en-v1.5")
            self.model_status = "ready"
            logger.info("FastEmbed BAAI/bge-small-en-v1.5 ONNX runtime initialized.")
        except Exception as e:
            logger.critical(
                f"FastEmbed ONNX initialization failed: {e}. Semantic embedding disabled."
            )
            if not self.exact_match_fallback:
                self.model_status = "failed"
                raise RuntimeError(
                    f"FastEmbed ONNX failed to initialize and exact_match_fallback is False: {e}"
                ) from e
            self.embedding_model = None
            self.model_status = "degraded_exact_match_only"

    @property
    def is_semantic_enabled(self) -> bool:
        return self.embedding_model is not None

    def _get_embedding(self, text: str) -> Optional[np.ndarray]:
        """Return a validated model vector, never mix hash and model embeddings."""
        if self.embedding_model is not None:
            try:
                vec = np.asarray(next(iter(self.embedding_model.embed([text]))), dtype="<f4")
                if vec.shape != (_EMBEDDING_DIM,) or not np.isfinite(vec).all():
                    raise ValueError("Invalid embedding shape or values")
                norm = float(np.linalg.norm(vec))
                if not np.isfinite(norm) or norm <= 0:
                    raise ValueError("Invalid embedding norm")
                return vec / norm
            except Exception:
                logger.warning("Embedding inference failed; using exact-match cache only")
                if not self.exact_match_fallback:
                    raise
        return None

    @staticmethod
    def _decode_embedding(blob: bytes) -> Optional[np.ndarray]:
        if len(blob) != len(_EMBEDDING_PREFIX) + _EMBEDDING_DIM * 4:
            return None
        if not blob.startswith(_EMBEDDING_PREFIX):
            return None
        vec = np.frombuffer(blob, dtype="<f4", offset=len(_EMBEDDING_PREFIX))
        if not np.isfinite(vec).all():
            return None
        norm = float(np.linalg.norm(vec))
        if not np.isfinite(norm) or not 0.99 <= norm <= 1.01:
            return None
        return vec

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
        canonical = json.dumps(messages, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        prompt_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest() if prompt_str else ""
        sys_hash = (
            hashlib.sha256(system_prompt.encode("utf-8")).hexdigest() if system_prompt else "none"
        )
        tools_hash = (
            hashlib.sha256(json.dumps(tools or [], sort_keys=True).encode("utf-8")).hexdigest()
            if tools
            else "none"
        )
        rounded_temp = float(temperature if temperature is not None else 0.7)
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
        if cache_control and any(x in cache_control.lower() for x in ("no-cache", "no-store")):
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

        now = time.time()

        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            # 1. Exact hash fast-path with multi-tenant isolation
            row = conn.execute(
                """
                SELECT response_json, expires_at FROM semantic_cache
                WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ? AND temperature = ? AND prompt_hash = ? AND expires_at > ?
                ORDER BY id DESC LIMIT 1
                """,
                (t_id, m_id, sys_hash, tools_hash, rounded_temp, prompt_hash, now),
            ).fetchone()
            if row:
                resp = json.loads(row["response_json"])
                resp["sentinel_cache_hit"] = True
                resp["sentinel_similarity"] = 1.0
                return resp, 1.0

            # Bounded newest-first scan. Read only vector blobs, not response bodies.
            if not self.is_semantic_enabled:
                return None
            candidates = conn.execute(
                """
                SELECT id, embedding FROM semantic_cache
                WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ? AND temperature = ? AND expires_at > ?
                ORDER BY id DESC LIMIT ?
                """,
                (t_id, m_id, sys_hash, tools_hash, rounded_temp, now, self.max_semantic_candidates),
            )
            batch = candidates.fetchmany(_SCAN_BATCH)
            if not batch:
                return None
            query_vec = self._get_embedding(prompt_str)
            if query_vec is None:
                return None

            best_score = -1.0
            best_id: Optional[int] = None
            while batch:
                vectors = []
                ids = []
                for candidate in batch:
                    vector = self._decode_embedding(candidate["embedding"])
                    if vector is not None:
                        vectors.append(vector)
                        ids.append(candidate["id"])
                if vectors:
                    scores = np.stack(vectors) @ query_vec
                    winner = int(np.argmax(scores))
                    score = float(np.clip(scores[winner], -1.0, 1.0))
                    if score > best_score:
                        best_score = score
                        best_id = ids[winner]
                batch = candidates.fetchmany(_SCAN_BATCH)

            if best_id is not None and best_score >= self.similarity_threshold:
                row = conn.execute(
                    "SELECT response_json FROM semantic_cache WHERE id = ? AND expires_at > ?",
                    (best_id, time.time()),
                ).fetchone()
                if row:
                    resp = json.loads(row["response_json"])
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
        for choice in choices:
            msg = choice.get("message", {})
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

        from sentinelgate.services.guardrails import PIIGuardrail, SecretRedactor

        def contains_sensitive(value: Any) -> bool:
            if isinstance(value, str):
                _, detected = SecretRedactor.redact_text(value, {}, {})
                pii: Dict[str, str] = {}
                PIIGuardrail.mask_text(value, pii)
                return bool(detected or pii)
            if isinstance(value, dict):
                return any(contains_sensitive(k) or contains_sensitive(v) for k, v in value.items())
            if isinstance(value, list):
                return any(contains_sensitive(v) for v in value)
            return False

        # Inspect strings, not numerical metadata such as Unix timestamps.
        if contains_sensitive(response) or contains_sensitive(prompt_str + system_prompt):
            return False
        resp_clean = dict(response)
        resp_clean.pop("sentinel_cache_hit", None)
        resp_clean.pop("sentinel_similarity", None)
        serialized_response = json.dumps(resp_clean)
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        if ttl <= 0 or len(serialized_response.encode("utf-8")) > _MAX_RESPONSE_BYTES:
            return False

        vec = self._get_embedding(prompt_str) if self.is_semantic_enabled else None
        embedding = _EMBEDDING_PREFIX + vec.astype("<f4").tobytes() if vec is not None else b""
        now = time.time()
        expires_at = now + ttl
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Replace exact-key duplicates atomically across workers.
            conn.execute(
                """
                DELETE FROM semantic_cache
                WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ?
                AND temperature = ? AND prompt_hash = ?
                """,
                (t_id, m_id, sys_hash, tools_hash, rounded_temp, prompt_hash),
            )
            # Keep each cleanup transaction bounded; the expiration index serves this query.
            conn.execute(
                """
                DELETE FROM semantic_cache WHERE id IN (
                    SELECT id FROM semantic_cache WHERE expires_at <= ? LIMIT 256
                )
                """,
                (now,),
            )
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
                    prompt_str[:1000],
                    embedding,
                    serialized_response,
                    prompt_tokens,
                    completion_tokens,
                    now,
                    expires_at,
                ),
            )
        return True
