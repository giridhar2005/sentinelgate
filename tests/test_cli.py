"""Tests for SentinelGate command-line interface entrypoints."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from tomllib import loads

import pytest

from sentinelgate.cli import main


def test_cli_help_flag(capsys):
    """Verify sentinelgate CLI prints help cleanly."""
    sys_argv_orig = sys.argv
    sys.argv = ["sentinelgate", "--help"]
    try:
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 0
        captured = capsys.readouterr()
        assert "Single-host LLM gateway with deterministic routing" in captured.out
    finally:
        sys.argv = sys_argv_orig


def test_cli_version_subcommand(capsys):
    """Verify sentinelgate version prints version and platform."""
    sys_argv_orig = sys.argv
    sys.argv = ["sentinelgate", "version"]
    try:
        main()
        captured = capsys.readouterr()
        project = loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
        assert f"SentinelGate {project['project']['version']}" in captured.out
    finally:
        sys.argv = sys_argv_orig


def test_http_version_matches_project_metadata(test_app):
    project = loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    version = project["project"]["version"]
    client, app = test_app
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["version"] == app.version == version
    assert response.headers["Server"] == f"SentinelGate/{version}"


def test_cli_validate_config_subcommand(capsys):
    """Verify sentinelgate validate-config successfully parses config."""
    sys_argv_orig = sys.argv
    sys.argv = ["sentinelgate", "validate-config", "--config", "config.example.yaml"]
    try:
        main()
        captured = capsys.readouterr()
        assert "is valid" in captured.out
    finally:
        sys.argv = sys_argv_orig


def test_cli_vacuum_subcommand(tmp_path, capsys):
    """Verify sentinelgate vacuum checkpoints and VACUUMs sqlite."""
    import sqlite3

    db_file = tmp_path / "test_vacuum.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE foo (id INT);")
    conn.execute("INSERT INTO foo VALUES (1);")
    conn.commit()
    conn.close()

    sys_argv_orig = sys.argv
    sys.argv = ["sentinelgate", "vacuum", "--db", str(db_file)]
    try:
        main()
        captured = capsys.readouterr()
        assert "Successfully checkpointed and vacuumed" in captured.out
    finally:
        sys.argv = sys_argv_orig


def test_cli_argument_parsing(monkeypatch):
    """Verify CLI flags properly populate environment variables."""
    import uvicorn

    called_config = {}

    def fake_run(app_str, **kwargs):
        called_config["app"] = app_str
        called_config.update(kwargs)

    monkeypatch.setattr(uvicorn, "run", fake_run)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("SENTINELGATE_CONFIG", raising=False)
    monkeypatch.delenv("SENTINELGATE_DB", raising=False)
    monkeypatch.delenv("SENTINELGATE_BIND_HOST", raising=False)
    monkeypatch.delenv("SENTINELGATE_BIND_PORT", raising=False)

    sys_argv_orig = sys.argv
    sys.argv = ["sentinelgate", "--port", "9090", "--host", "127.0.0.1", "--demo", "--workers", "2"]
    try:
        main()
        assert called_config["port"] == 9090
        assert called_config["host"] == "127.0.0.1"
        assert called_config["workers"] == 2
        assert os.environ["SENTINELGATE_BIND_HOST"] == "127.0.0.1"
        assert os.environ["SENTINELGATE_BIND_PORT"] == "9090"
    finally:
        sys.argv = sys_argv_orig
        # Ensure DEMO_MODE does not leak into subsequent tests
        os.environ.pop("DEMO_MODE", None)
        os.environ.pop("SENTINELGATE_CONFIG", None)
        os.environ.pop("SENTINELGATE_DB", None)
        os.environ.pop("SENTINELGATE_BIND_HOST", None)
        os.environ.pop("SENTINELGATE_BIND_PORT", None)
