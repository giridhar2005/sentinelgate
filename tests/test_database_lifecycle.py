from __future__ import annotations

import sqlite3

import pytest

from sentinelgate.core.database import managed_connection


def test_connection_commits_and_closes(tmp_path):
    path = str(tmp_path / "test.db")
    with managed_connection(path) as conn:
        conn.execute("CREATE TABLE items (value INTEGER)")
        conn.execute("INSERT INTO items VALUES (1)")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        conn.execute("SELECT 1")
    with managed_connection(path) as reader:
        assert reader.execute("SELECT value FROM items").fetchone() == (1,)


def test_connection_rolls_back_and_closes(tmp_path):
    path = str(tmp_path / "test.db")
    with managed_connection(path) as conn:
        conn.execute("CREATE TABLE items (value INTEGER)")
    with pytest.raises(RuntimeError, match="abort"):
        with managed_connection(path) as failed:
            failed.execute("INSERT INTO items VALUES (1)")
            raise RuntimeError("abort")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        failed.execute("SELECT 1")
    with managed_connection(path) as reader:
        assert reader.execute("SELECT COUNT(*) FROM items").fetchone() == (0,)
