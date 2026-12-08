"""SentinelGate: Zero-Bloat, Production-Grade OpenAI-Compatible LLM Gateway."""

from __future__ import annotations

from sentinelgate._version import __version__
from sentinelgate.main import app, create_app

__all__ = ["app", "create_app", "__version__"]
