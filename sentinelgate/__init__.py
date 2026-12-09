"""SentinelGate: Zero-Bloat, Production-Grade OpenAI-Compatible LLM Gateway."""

from __future__ import annotations

from sentinelgate._version import __version__
from sentinelgate.main import create_app


def __getattr__(name: str):
    if name == "app":
        from sentinelgate.main import app

        return app
    raise AttributeError(name)


__all__ = ["app", "create_app", "__version__"]
