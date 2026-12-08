#!/usr/bin/env bash
# ==============================================================================
# SentinelGate Production Audit & Release Verification Gate
# Runs Python verification locally, with benchmark and packaging artifacts in
# temporary storage. CI additionally gates frontend and container artifacts.
# ==============================================================================

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

uv sync --locked --extra dev
uv export --locked --no-emit-project --extra dev -o "$scratch/dev.txt" >/dev/null

# ANSI Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
BLUE='\033[0;34m'
BOLD='\033[1m'
NC='\033[0m' # No Color

echo -e "${BOLD}${BLUE}======================================================================${NC}"
echo -e "${BOLD}${BLUE}          SentinelGate Comprehensive Release Audit Suite              ${NC}"
echo -e "${BOLD}${BLUE}======================================================================${NC}"

run_gate() {
    local gate_name="$1"
    shift
    echo -e "\n${BOLD}[*] Executing Gate: ${gate_name}...${NC}"
    if "$@"; then
        echo -e "${GREEN}[✔] PASS: ${gate_name}${NC}"
    else
        echo -e "${RED}[✘] FAIL: ${gate_name}${NC}"
        echo -e "${RED}[!] Release audit failed at gate: ${gate_name}${NC}"
        exit 1
    fi
}

# Gate 1: Code Linting
run_gate "Ruff Linter Checks" uv run --locked --no-sync ruff check sentinelgate tests scripts

# Gate 2: Code Formatting
run_gate "Ruff Formatting Checks" uv run --locked --no-sync ruff format --check sentinelgate tests scripts

# Gate 3: Type Checking
run_gate "Mypy Type Checking" uv run --locked --no-sync mypy sentinelgate

# Gate 4: Supply Chain Vulnerability Scan
run_gate "Pip-Audit Dependency Vulnerability Scan" uv run --locked --no-sync pip-audit \
    --disable-pip --require-hashes -r "$scratch/dev.txt"

# Gate 5: Pytest Suite with Coverage (>=85% Gate)
run_gate "Offline Pytest Suite (85% Coverage Gate)" uv run --locked --no-sync pytest \
    -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85

export FASTEMBED_CACHE_PATH="$scratch/fastembed"
run_gate "Pinned Embedding Snapshot" uv run --locked --no-sync python \
    scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH"
export HF_HUB_OFFLINE=1
run_gate "Model Integration Tests" uv run --locked --no-sync pytest --model-integration -m model_integration

mkdir -p "$scratch/benchmarks" "$scratch/scripts"
cp scripts/generate_benchmarks_doc.py "$scratch/scripts/"

# Gate 6: Live HTTP Gateway Benchmark (<30s)
run_gate "Live HTTP Quick Benchmark" uv run --locked --no-sync python benchmarks/bench.py \
    --quick --output "$scratch/benchmarks/results.json"

# Gate 7: Speculative Hedging Simulation Benchmark
run_gate "Speculative Latency Hedging Benchmark" uv run --locked --no-sync python \
    benchmarks/bench_hedging.py --output "$scratch/benchmarks/hedging_results.json"

# Gate 8: Benchmark Documentation Sync
run_gate "BENCHMARKS.md Documentation Generator" uv run --locked --no-sync python \
    "$scratch/scripts/generate_benchmarks_doc.py"

# Gate 9: Markdown Link & Prose Quality Verification
run_gate "Markdown Link & Prose Validation" uv run --locked --no-sync python -c "
import re, os, sys

docs = ['README.md', 'BENCHMARKS.md', 'docs/SECURITY.md', 'docs/INTEGRATIONS.md', 'docs/CONFIGURATION.md']
banned = ['revolutionary', 'cutting-edge', 'game-changer', 'seamless', 'robust', 'empower', 'delve', 'next-gen']

for doc in docs:
    if not os.path.exists(doc):
        continue
    with open(doc) as f:
        text = f.read()
    # Check banned words
    for w in banned:
        if re.search(r'\b' + re.escape(w) + r'\b', text, re.IGNORECASE):
            print(f'ERROR: Banned word \"{w}\" found in {doc}')
            sys.exit(1)
    # Check links
    links = re.findall(r'\[([^\]]+)\]\(([^)]+)\)', text)
    for label, target in links:
        if target.startswith('http') or target.startswith('#') or target.startswith('mailto:'):
            continue
        clean = target.split('#')[0]
        if not clean:
            continue
        if not os.path.exists(clean) and not os.path.exists(os.path.join(os.path.dirname(doc), clean)):
            print(f'ERROR: Broken link \"{target}\" found in {doc}')
            sys.exit(1)
print('All markdown docs validated successfully.')
"

run_gate "Reproducible Distributions" bash scripts/build_distributions.sh "$scratch/dist"
run_gate "Installed Wheel Smoke and Dependency Audit" env \
    SENTINELGATE_WHEEL_AUDIT="$scratch/wheel-audit.json" \
    bash scripts/test_package_acceptance.sh "$scratch"/dist/*.whl

echo -e "\n${BOLD}${GREEN}======================================================================${NC}"
echo -e "${BOLD}${GREEN}  [✔] All Python release audit gates passed.                       ${NC}"
echo -e "${BOLD}${GREEN}======================================================================${NC}"
