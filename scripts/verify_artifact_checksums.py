#!/usr/bin/env python3
"""Verify committed SHA256SUMS manifests using their directory-local paths."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path


def verify_manifest(root: Path, manifest: Path) -> tuple[int, list[str]]:
    checked = 0
    errors: list[str] = []
    for line_number, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            expected, name = line.split(maxsplit=1)
        except ValueError:
            errors.append(f"{manifest}:{line_number}: malformed checksum entry")
            continue

        relative = Path(name.lstrip("*"))
        local_path = manifest.parent / relative
        root_path = root / relative
        # `shasum -c` is conventionally run from the manifest directory.
        # Some older repository manifests also store root-relative paths.
        path = local_path if local_path.is_file() else root_path
        checked += 1
        if not path.is_file():
            errors.append(f"{manifest}:{line_number}: missing {relative}")
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            errors.append(
                f"{manifest}:{line_number}: checksum mismatch for {relative} "
                f"(expected {expected}, got {actual})"
            )
    return checked, errors


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    manifests = sorted(
        {
            *(root / "benchmarks/artifacts").rglob("SHA256SUMS"),
            *(root / "research").rglob("SHA256SUMS"),
        }
    )
    total = 0
    errors: list[str] = []
    for manifest in manifests:
        count, failures = verify_manifest(root, manifest)
        total += count
        errors.extend(failures)
    print(f"Verified {total} entries across {len(manifests)} manifests.")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("All artifact checksums match.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
