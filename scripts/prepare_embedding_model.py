"""Provision the verified BGE model snapshot used by CI and the container."""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from huggingface_hub import snapshot_download

from sentinelgate.services.embedding_contract import (
    MODEL_FILES,
    MODEL_REPOSITORY,
    MODEL_REVISION,
    verify_model_files,
)


def prepare_model(cache_dir: Path, *, offline: bool = False) -> Path:
    snapshot = Path(
        snapshot_download(
            MODEL_REPOSITORY,
            revision=MODEL_REVISION,
            cache_dir=cache_dir,
            allow_patterns=list(MODEL_FILES),
            local_files_only=offline,
            token=False,
        )
    )
    verify_model_files(snapshot)

    # FastEmbed looks up the default ref in the local Hugging Face cache.
    refs_dir = snapshot.parent.parent / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=refs_dir, delete=False) as ref:
        ref.write(MODEL_REVISION)
    temporary_ref = Path(ref.name)
    try:
        temporary_ref.replace(refs_dir / "main")
    finally:
        temporary_ref.unlink(missing_ok=True)
    return snapshot


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache_dir", type=Path)
    parser.add_argument("--offline", action="store_true", help="Verify a cached snapshot.")
    args = parser.parse_args()
    print(prepare_model(args.cache_dir, offline=args.offline))
