"""Project the pinned historical corpus onto prompt and lineage fields only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from research.routing.audit_corpus import UPSTREAM_FILES
from research.routing.benefit_folds import ARTIFACTS, published_rows
from research.routing.confirmation_intake import (
    HistoricalRow,
    historical_bytes,
    verify_core_history_bytes,
    verify_history,
)
from research.routing.dataset import SourceManifest, file_sha256, stable_id
from research.routing.prepare import SOURCE
from research.routing.research_io import publish_bytes

ORIGINS = {
    "cot_lib": "cot-lib",
    "ori_mmlu": "mmlu",
    "scibench": "scibench",
    "stemez": "stemez",
    "theoremQA": "theoremqa",
}


def project(upstream: Path) -> bytes:
    import duckdb

    audit = json.loads((ARTIFACTS / "phase4ar/data-audit.json").read_bytes())
    if file_sha256(SOURCE) != audit["source_manifest_sha256"] or any(
        file_sha256(upstream / name) != digest for name, digest in UPSTREAM_FILES.items()
    ):
        raise ValueError("Historical source or upstream parquet checksum mismatch.")
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    rows: list[HistoricalRow] = []
    with duckdb.connect(config={"threads": 1}) as connection:
        for name, pool in (
            ("test.parquet", "mmlu-prox-partitions"),
            ("validation.parquet", "mmlu-prox-few-shot"),
        ):
            values = connection.execute(
                "SELECT question_id, question_id_src, src, category, question FROM read_parquet(?)",
                [str(upstream / name)],
            ).fetchall()
            for request, parent, origin, subject, stem in values:
                family, category = origin.split("-", 1)
                rows.append(
                    HistoricalRow.model_validate(
                        {
                            "request_id": stable_id(source.prompt_source, source.language, request),
                            "origin": ORIGINS[family],
                            "origin_row_id": f"{category}:{parent}",
                            "subject": subject,
                            "question": stem,
                            "pool": pool,
                        }
                    )
                )

    verify_history(
        rows,
        {key: row.subject for key, row in published_rows().items()},
        audit["upstream"]["few_shot_pool_rows"],
    )
    if len({row.request_id for row in rows}) != len(rows):
        raise ValueError("Historical projection repeats a request identity.")
    verify_core_history_bytes(rows)
    return historical_bytes(rows)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--upstream", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    publish_bytes(args.output, project(args.upstream))


if __name__ == "__main__":
    main()
