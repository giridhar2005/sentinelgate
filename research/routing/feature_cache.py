"""Profile-local persistence for verified offline BGE feature batches."""

from __future__ import annotations

import hashlib
import hmac
import json
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import numpy as np

from sentinelgate.services.embeddings import BGE_CONTRACT

_FORMAT = "sentinelgate-routing-embedding-batch-v1"
_MAX_BATCHES = 512
_MAX_ROWS = 32


class EmbeddingCache:
    def __init__(self, directory: Path, schema: str) -> None:
        self.directory = directory
        self._write_lock = Lock()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.identity = (
            _FORMAT,
            schema,
            BGE_CONTRACT.identity,
            version("fastembed"),
            version("onnxruntime"),
            version("numpy"),
        )

    def _file(self, texts: list[str]) -> Path:
        if not 1 <= len(texts) <= _MAX_ROWS:
            raise ValueError("Invalid embedding cache batch size.")
        payload = json.dumps([self.identity, texts], ensure_ascii=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode()).hexdigest()
        return self.directory / f"{digest}.bin"

    @staticmethod
    def _valid(vectors: np.ndarray, rows: int) -> bool:
        return (
            vectors.shape == (rows, BGE_CONTRACT.dimensions)
            and bool(np.isfinite(vectors).all())
            and np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)
        )

    def read(self, texts: list[str]) -> np.ndarray | None:
        size = 32 + len(texts) * BGE_CONTRACT.dimensions * np.dtype(BGE_CONTRACT.dtype).itemsize
        target = self._file(texts)
        try:
            with target.open("rb") as stream:
                data = stream.read(size + 1)
        except FileNotFoundError:
            return None
        if len(data) != size or not hmac.compare_digest(
            data[:32], hashlib.sha256(target.stem.encode() + data[32:]).digest()
        ):
            return None
        matrix = np.frombuffer(data, dtype=BGE_CONTRACT.dtype, offset=32).reshape(
            len(texts), BGE_CONTRACT.dimensions
        )
        return matrix if self._valid(matrix, len(texts)) else None

    def write(self, texts: list[str], vectors: np.ndarray) -> None:
        destination = self._file(texts)
        encoded = np.asarray(vectors, dtype=BGE_CONTRACT.dtype)
        if not self._valid(encoded, len(texts)):
            raise ValueError("Embedding cache received invalid vectors.")
        with self._write_lock:
            if (
                not destination.exists()
                and sum(1 for _ in self.directory.glob("*.bin")) >= _MAX_BATCHES
            ):
                return
            data = encoded.tobytes()
            with NamedTemporaryFile(dir=self.directory, prefix=".batch-", delete=False) as stream:
                temporary = Path(stream.name)
                try:
                    stream.write(hashlib.sha256(destination.stem.encode() + data).digest())
                    stream.write(data)
                    stream.close()
                    temporary.replace(destination)
                finally:
                    temporary.unlink(missing_ok=True)
