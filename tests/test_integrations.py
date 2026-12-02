from __future__ import annotations

import pytest

from examples.integrations.e2b_and_deepinfra_guardrail import (
    DEEPINFRA_OPENAI_BASE_URL,
    build_deepinfra_provider_config,
    guarded_sandbox_run,
)
from sentinelgate.services.discovery import ProviderDiscovery


@pytest.mark.asyncio
async def test_deepinfra_auto_discovery_and_config(monkeypatch):
    monkeypatch.setenv("DEEPINFRA_API_KEY", "di_test_1234567890")
    info = await ProviderDiscovery.discover()
    assert info["cloud"]["deepinfra"]["active"] is True
    assert info["cloud"]["deepinfra"]["preview"] == "di_test...890"

    cfg = build_deepinfra_provider_config()
    assert cfg["deepinfra"]["base_url"] == DEEPINFRA_OPENAI_BASE_URL
    assert cfg["deepinfra"]["type"] == "openai_compatible"


def test_guarded_sandbox_run_blocks_ssrf_and_shell_before_execution():
    executed: list[str] = []

    def fake_e2b_run_code(cmd: str) -> str:
        executed.append(cmd)
        return "ok"

    allowed_ok, res_ok = guarded_sandbox_run("python3 -c 'print(2 + 2)'", fake_e2b_run_code)
    assert allowed_ok is True
    assert res_ok == "ok"
    assert len(executed) == 1

    blocked_ssrf, ssrf_info = guarded_sandbox_run(
        "curl http://169.254.169.254/latest/meta-data/",
        fake_e2b_run_code,
    )
    assert blocked_ssrf is False
    assert ssrf_info["threat"] is not None
    assert len(executed) == 1

    blocked_shell, shell_info = guarded_sandbox_run(
        "rm -rf / --no-preserve-root",
        fake_e2b_run_code,
    )
    assert blocked_shell is False
    assert shell_info["threat"] is not None
    assert len(executed) == 1
