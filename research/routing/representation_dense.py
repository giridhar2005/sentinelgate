"""Prepare and profile the pinned, bounded dense feature cohort."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from time import perf_counter

import numpy as np

from research.routing.feature_cache import EmbeddingCache
from research.routing.features import embedding_matrix
from research.routing.representation_plan import development, group_subset, registered
from research.routing.research_io import publish_json
from research.routing.train import read_prompts
from sentinelgate.services.embeddings import (
    BGE_CONTRACT,
    get_shared_text_embedding,
    normalized_vector,
)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--profile", type=Path, required=True)
    args = cli.parse_args()
    if args.profile.exists():
        cli.error("Use a new profile destination.")
    plan, _ = registered()
    subset = group_subset(development(args.dataset), plan.group_seed, plan.dense_groups_per_outer)
    prompts = read_prompts(subset.rows)
    cache = EmbeddingCache(args.cache, plan.representation_schema)
    before = sum(1 for _ in args.cache.glob("*.bin"))
    started = perf_counter()
    cold = embedding_matrix(
        prompts, batch_size=plan.embedding_batch_size, workers=plan.embedding_workers, cache=cache
    )
    first = perf_counter() - started
    after = sum(1 for _ in args.cache.glob("*.bin"))
    started = perf_counter()
    warm = embedding_matrix(
        prompts, batch_size=plan.embedding_batch_size, workers=plan.embedding_workers, cache=cache
    )
    warm_wall = perf_counter() - started
    if not np.array_equal(cold, warm):
        raise ValueError("Warm vectors differ from the initial feature extraction.")
    embedder = get_shared_text_embedding()
    latency = []
    single_drift = []
    boundary_drift = []
    for i in np.linspace(0, len(prompts) - 1, 16, dtype=int):
        started = perf_counter()
        single = normalized_vector(
            next(iter(embedder.embed([prompts[i].text], batch_size=1, parallel=None)))
        )
        latency.append((perf_counter() - started) * 1000)
        padded = normalized_vector(
            next(
                iter(embedder.embed(["\n" + prompts[i].text + "\n  "], batch_size=1, parallel=None))
            )
        )
        single_drift.append(float(np.max(np.abs(single - warm[i]))))
        boundary_drift.append(float(np.max(np.abs(single - padded))))
    publish_json(
        args.profile,
        {
            "schema_version": 1,
            "representation_schema": plan.representation_schema,
            "bge_contract": BGE_CONTRACT.identity,
            "cache_identity": cache.identity,
            "requests": len(prompts),
            "groups": len(set(subset.groups)),
            "request_ids": [row.request_id for row in subset.rows],
            "embedding_workers": plan.embedding_workers,
            "embedding_batch_size": plan.embedding_batch_size,
            "batches_existing_initially": before,
            "batches_newly_written": after - before,
            "batches_after": after,
            "first_wall_s_including_startup": first,
            "warm_wall_s": warm_wall,
            "warm_exact": True,
            "single_online_encoder_ms_p50_p95": np.quantile(latency, [0.5, 0.95]).tolist(),
            "single_online_encoder_mean_ms": float(np.mean(latency)),
            "single_vs_batch_max_vector_delta": max(single_drift),
            "single_boundary_padding_max_vector_delta": max(boundary_drift),
            "raw_vector_bytes": warm.nbytes,
            "raw_matrix_float64_sha256": hashlib.sha256(
                warm.astype("<f8", copy=False).tobytes()
            ).hexdigest(),
        },
    )


if __name__ == "__main__":
    main()
