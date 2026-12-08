# Contributing to SentinelGate

Thank you for your interest in contributing to SentinelGate! We welcome contributions ranging from bug fixes and documentation improvements to new model providers and firewall rules.

---

## Code of Conduct

All contributors and participants are expected to adhere to our [Code of Conduct](CODE_OF_CONDUCT.md). Please treat others with respect and constructive collaboration.

---

## Development Setup

SentinelGate is built with Python 3.11+, FastAPI, and [Astral uv](https://github.com/astral-sh/uv).

### 1. Prerequisites
- Python 3.11, 3.12, or 3.13. Python 3.10 cannot install the patched filelock dependency.
- `uv` package manager (`curl -LsSf https://astral.sh/uv/install.sh | sh` or `brew install uv`)
- Git

### 2. Clone and Install
```bash
git clone https://github.com/giridhar2005/sentinelgate.git
cd sentinelgate

# Install all dev dependencies and gateway package in editable mode
uv sync --locked --extra dev
```

### 3. Run Locally
```bash
# Run CLI server
uv run sentinelgate --host 127.0.0.1 --port 8000
```

### Verification

```bash
# Runs without model weights or access to a live provider.
uv run --locked pytest -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85

# Fetch the verified snapshot, then run the real ONNX tests offline.
export FASTEMBED_CACHE_PATH="$PWD/.cache/fastembed"
uv run --locked python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH"
HF_HUB_OFFLINE=1 uv run --locked pytest --model-integration -m model_integration

# Build and smoke-test an installed wheel from outside the source checkout.
bash scripts/test_package_acceptance.sh
```

The frontend uses the Node version in `.node-version` and the npm version in
`frontend/package.json`. From `frontend/`, run `npm ci`, `npm audit --audit-level=info`,
and `npm run build`. CI also builds, smoke-tests, and scans the native Linux
amd64 and arm64 images. Release jobs consume the verified artifacts from the
same run.

---

## Quality Gates & Verification

Before submitting a pull request, ensure all local verification checks pass:

```bash
# 1. Run Ruff Lint & Format Checks
uv run ruff check sentinelgate tests scripts
uv run ruff format --check sentinelgate tests scripts

# 2. Run Mypy Type Checking (Strict)
uv run mypy sentinelgate

# 3. Run Full Test Suite with 85% Minimum Coverage Gate
uv run pytest -v --cov=sentinelgate --cov-fail-under=85

# 4. Verify Local Quick Benchmark
uv run python benchmarks/bench.py --quick
```

---

## Pull Request Guidelines

1. **Branch Naming**: Use descriptive prefixes like `feat/`, `fix/`, `docs/`, or `refactor/` (e.g., `feat/add-groq-provider`).
2. **Atomic Commits**: Keep commits focused and logically grouped. Follow Conventional Commits format (`feat: ...`, `fix: ...`).
3. **Tests Required**: Every new feature or bug fix must include comprehensive unit and integration tests.
4. **Coverage**: New code must maintain or exceed the 85% coverage threshold.
5. **No Broken Links**: Ensure documentation paths and internal links are valid.

---

## Security Disclosures

If you discover a security vulnerability, please do not file a public GitHub issue. Refer to our [Security Policy](SECURITY.md) for confidential reporting procedures.
