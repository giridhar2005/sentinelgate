"""Compare cold sequential and bucketed embedding batches against warm replay."""

from __future__ import annotations

import argparse
import json
import platform
import time
from pathlib import Path

import numpy as np

from research.routing.feature_cache import EmbeddingCache
from research.routing.features import SCHEMA, embedding_matrix
from research.routing.train import choose_groups, load_split, read_prompts, validate_prepared
from sentinelgate.services.embeddings import get_shared_text_embedding, normalized_vector


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--cache-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.cache_root.exists():
        parser.error("Use fresh output and cache paths.")

    manifest = validate_prepared(args.dataset)
    seed = manifest["partition"]["seed"]
    rows = choose_groups(load_split(args.dataset, manifest, "validation"), 160, seed)[:64]
    prompts = read_prompts(rows)
    embedder = get_shared_text_embedding()
    texts = [request.text for request in prompts]
    next(iter(embedder.embed(texts[:1], batch_size=1, parallel=None)))
    reference_seconds, cold_seconds, warm_seconds, drift = [], [], [], []
    for repeat in range(2):
        start = time.perf_counter()
        reference = np.asarray(
            [
                normalized_vector(vector)
                for vector in embedder.embed(texts, batch_size=32, parallel=None)
            ]
        )
        reference_seconds.append(time.perf_counter() - start)

        cache = EmbeddingCache(args.cache_root / str(repeat), SCHEMA)
        start = time.perf_counter()
        cold = embedding_matrix(prompts, workers=4, cache=cache)
        cold_seconds.append(time.perf_counter() - start)
        start = time.perf_counter()
        warm = embedding_matrix(prompts, workers=4, cache=EmbeddingCache(cache.directory, SCHEMA))
        warm_seconds.append(time.perf_counter() - start)
        if not np.array_equal(cold, warm):
            raise ValueError("Warm replay altered the cached vectors.")
        drift.append(float(np.max(np.abs(reference - cold))))
    result = {
        "scope": "embedding_feature_extraction_only",
        "requests": len(prompts),
        "repetitions": 2,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "batch_size": 32,
        "input_subset": "first 64 rows of fixed 160-group validation pilot",
        "request_ids": [row.request_id for row in rows],
        "sequential_seconds": reference_seconds,
        "bucketed_four_workers_cold_seconds": cold_seconds,
        "warm_cache_seconds": warm_seconds,
        "max_abs_drift_from_sequential": drift,
        "warm_vectors_equal_cold": True,
    }
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
