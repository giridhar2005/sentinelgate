"""Smoke-test an installed distribution without importing the source checkout."""

from __future__ import annotations

import argparse
from importlib.metadata import distribution, version

from fastapi.testclient import TestClient
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    args = parser.parse_args()

    from sentinelgate import __version__, app

    installed = distribution("sentinelgate")
    assert installed.version == __version__ == args.version
    python_versions = SpecifierSet(installed.metadata["Requires-Python"])
    assert "3.10.999" not in python_versions and "3.11" in python_versions
    requirements = {req.name: req for req in map(Requirement, installed.requires or [])}
    filelock = requirements["filelock"].specifier
    assert "4.2.12" not in filelock and version("filelock") in filelock
    with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 5000)) as client:
        health = client.get("/health")
        health.raise_for_status()
        assert health.json()["version"] == installed.version
        assert client.get("/health/ready").json()["status"] == "ready"
        dashboard = client.get("/dashboard")
        dashboard.raise_for_status()
        assert "SentinelGate" in dashboard.text
        response = client.post(
            "/v1/chat/completions",
            json={"messages": [{"role": "user", "content": "Hello"}]},
        )
        response.raise_for_status()
        assert response.json()["object"] == "chat.completion"
    print(f"SentinelGate wheel {installed.version} passed HTTP smoke checks")


if __name__ == "__main__":
    main()
