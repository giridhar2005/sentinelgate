.PHONY: help install dev run test bench lint format clean docker-build docker-run docker-ollama docker-stop frontend-install frontend-build frontend-dev

# Default target
help:
	@echo "SentinelGate Developer Commands:"
	@echo "  make install         Install package in editable mode with development dependencies"
	@echo "  make dev             Run SentinelGate with hot-reloading on port 8000"
	@echo "  make run             Run SentinelGate in production mode"
	@echo "  make test            Execute the offline pytest suite"
	@echo "  make bench           Run local latency and cache benchmark script"
	@echo "  make lint            Run Ruff linter"
	@echo "  make format          Auto-format codebase using Ruff"
	@echo "  make clean           Remove temporary caches, SQLite SHM/WAL files, and build artifacts"
	@echo "  make docker-build    Build production multi-stage Docker image"
	@echo "  make docker-run      Start containerized gateway stack (docker compose)"
	@echo "  make docker-ollama   Start 100% offline gateway + Ollama local model stack"
	@echo "  make docker-stop     Stop running docker compose containers"
	@echo "  make frontend-build  Compile React TypeScript dashboard distribution"

install:
	uv sync --locked --extra dev

dev:
	uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

run:
	uv run python -m sentinelgate --host 0.0.0.0 --port 8000

test:
	uv run --locked pytest -m 'not model_integration' -v

bench:
	uv run python benchmarks/bench.py

benchmark:
	uv run python benchmarks/load_test.py --iterations 1000 --concurrency 50

lint:
	uv run ruff check .

format:
	uv run ruff format .

clean:
	rm -rf .pytest_cache .ruff_cache __pycache__ */__pycache__ */*/__pycache__ *.egg-info build dist frontend/dist
	rm -f sentinelgate.db-shm sentinelgate.db-wal

docker-build:
	docker build --build-arg "SOURCE_DATE_EPOCH=$$(git log -1 --format=%ct)" -t sentinelgate:latest .

docker-run:
	docker compose up -d

docker-ollama:
	docker compose -f docker-compose.ollama.yml up -d

docker-stop:
	docker compose down

frontend-install:
	cd frontend && npm ci

frontend-build:
	cd frontend && npm run build

frontend-dev:
	cd frontend && npm run dev
