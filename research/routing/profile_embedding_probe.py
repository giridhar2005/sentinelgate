"""Measure one bounded BGE configuration in a fresh process."""

from __future__ import annotations

import argparse
import os
import platform
import resource
import time
from importlib.metadata import version
from pathlib import Path

import numpy as np

from research.routing.feature_cache import EmbeddingCache
from research.routing.features import SCHEMA, embedding_matrix
from research.routing.research_io import publish_json
from research.routing.train import choose_groups, load_split, read_prompts, validate_prepared
from sentinelgate.services.embeddings import BGE_CONTRACT, get_shared_text_embedding


def peak_bytes() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if platform.system() == "Darwin" else 1024
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), required=True)
    parser.add_argument("--batch-size", type=int, choices=(8, 16, 32), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path.")
    manifest = validate_prepared(args.dataset)
    rows = choose_groups(
        load_split(args.dataset, manifest, "validation"), 160, manifest["partition"]["seed"]
    )[:32]
    prompts = read_prompts(rows)
    process_peak_before_model = peak_bytes()
    start = time.perf_counter()
    embedder = get_shared_text_embedding()
    next(iter(embedder.embed([prompts[0].text], batch_size=1, parallel=None)))
    startup_wall_s = time.perf_counter() - start
    cache = EmbeddingCache(args.cache, SCHEMA)
    previous = sum(1 for _ in args.cache.glob("*.bin"))
    times = []
    matrices = []
    for _ in range(2):
        wall, cpu = time.perf_counter(), time.process_time()
        matrices.append(
            embedding_matrix(
                prompts,
                cache=cache,
                workers=args.workers,
                batch_size=args.batch_size,
            )
        )
        times.append({"wall_s": time.perf_counter() - wall, "cpu_s": time.process_time() - cpu})
    if not np.array_equal(matrices[0], matrices[1]):
        raise ValueError("Repeated embedding cache replay differs.")
    publish_json(
        args.output,
        {
            "schema_version": 1,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "embedding_contract": BGE_CONTRACT.identity,
            "onnxruntime": version("onnxruntime"),
            "threads": {
                k: os.getenv(k)
                for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "TOKENIZERS_PARALLELISM")
            },
            "request_ids": [row.request_id for row in rows],
            "batch_size": args.batch_size,
            "workers": args.workers,
            "cache_entries_before": previous,
            "cache_entries_after": sum(1 for _ in args.cache.glob("*.bin")),
            "process_peak_bytes_before_model": process_peak_before_model,
            "process_peak_bytes": peak_bytes(),
            "startup_wall_s": startup_wall_s,
            "passes": times,
            "repeat_exact": True,
        },
    )


if __name__ == "__main__":
    main()
