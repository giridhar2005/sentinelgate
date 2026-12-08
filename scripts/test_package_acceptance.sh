#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

if (( $# > 1 )); then
    echo "Usage: test_package_acceptance.sh [WHEEL]" >&2
    exit 2
fi

if (( $# == 1 )); then
    wheel=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
fi

cd "$root"
if (( $# == 0 )); then
    uv sync --locked --extra dev
    bash scripts/build_distributions.sh "$scratch/dist"
    wheels=("$scratch"/dist/*.whl)
    wheel=${wheels[0]}
fi

uv export --locked --no-emit-project --no-dev -o "$scratch/runtime-requirements.txt" >/dev/null
uv venv --python "$(cat .python-version)" "$scratch/venv"
wheel_python="$scratch/venv/bin/python"
uv pip sync --require-hashes --python "$wheel_python" "$scratch/runtime-requirements.txt"
uv pip install --no-deps --python "$wheel_python" "$wheel"

expected_version=$("$wheel_python" -I -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
(
    cd "$scratch"
    export SENTINELGATE_CONFIG="$scratch/empty.yaml"
    export SENTINELGATE_DB="$scratch/wheel-smoke.db"
    export FASTEMBED_CACHE_PATH="$scratch/model-cache"
    export HF_HUB_OFFLINE=1 DEMO_MODE=true
    echo '{}' > "$SENTINELGATE_CONFIG"
    "$scratch/venv/bin/sentinelgate" --help >/dev/null
    "$wheel_python" -I -m sentinelgate --help >/dev/null
    env -u OPENAI_API_KEY -u ANTHROPIC_API_KEY -u GROQ_API_KEY -u GEMINI_API_KEY \
        "$wheel_python" -I "$root/scripts/smoke_wheel.py" "$expected_version"
)

if [[ -n ${SENTINELGATE_WHEEL_AUDIT:-} ]]; then
    wheel_site=$("$wheel_python" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    uv run --locked --no-sync pip-audit --cache-dir "$scratch/pip-audit" \
        --path "$wheel_site" -f json -o "$SENTINELGATE_WHEEL_AUDIT"
fi
