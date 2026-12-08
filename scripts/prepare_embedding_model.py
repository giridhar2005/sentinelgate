"""Provision the verified BGE model snapshot used by CI and the container."""

from __future__ import annotations

import argparse
import hashlib
import tempfile
from pathlib import Path

from huggingface_hub import snapshot_download

MODEL_REPOSITORY = "Qdrant/bge-small-en-v1.5-onnx-Q"
MODEL_REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
MODEL_FILES = {
    "config.json": "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",
}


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
    for filename, expected_hash in MODEL_FILES.items():
        with (snapshot / filename).open("rb") as model_file:
            actual_hash = hashlib.file_digest(model_file, "sha256").hexdigest()
        if actual_hash != expected_hash:
            raise ValueError(f"SHA-256 mismatch for {filename} in model revision {MODEL_REVISION}")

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
