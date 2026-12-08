#!/usr/bin/env bash
set -euo pipefail

output=${1:?usage: build_distributions.sh OUTPUT_DIRECTORY}
mkdir -p "$output"
output=$(cd "$output" && pwd)
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct)}
uv lock --check
uv build --no-sources --sdist --out-dir "$scratch"
uv run --locked --no-sync python scripts/normalize_sdist.py "$scratch"/sentinelgate-*.tar.gz
uv build --no-sources --wheel --out-dir "$scratch" "$scratch"/sentinelgate-*.tar.gz
cp "$scratch"/sentinelgate-*.tar.gz "$scratch"/sentinelgate-*.whl "$output/"
