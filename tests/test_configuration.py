from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from sentinelgate.core.config import AppConfig, load_config


def test_unknown_top_level_config_key_fails_with_actionable_redacted_error(tmp_path, monkeypatch):
    monkeypatch.delenv("SENTINELGATE_CONFIG", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text("server:\n  port: 8000\n  porrt: secret-operator-value\n")

    with pytest.raises(ValueError, match=r"server\.porrt \(extra_forbidden\)") as error:
        load_config(str(path))

    assert "secret-operator-value" not in str(error.value)


def test_unknown_nested_provider_key_is_rejected(tmp_path, monkeypatch):
    monkeypatch.delenv("SENTINELGATE_CONFIG", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text(
        "providers:\n"
        "  example:\n"
        "    type: openai\n"
        "    models:\n"
        "      model-a:\n"
        "        input_cost_per_m: 1\n"
        "        output_cost_per_m: 2\n"
        "        input_cost: 3\n"
    )

    with pytest.raises(ValueError, match=r"providers\.example\.models\.model-a\.input_cost"):
        load_config(str(path))


def test_documented_legacy_configuration_fields_remain_accepted():
    config = AppConfig.model_validate(
        {
            "budget": {"enabled": False, "daily_limit_usd": 10},
            "evals": {"enabled": False, "sample_rate": 0.0},
            "guardrails": {"max_repair_attempts": 1},
        }
    )

    # These legacy fields remain accepted for config-file compatibility.
    # Budget enforcement and evaluation behavior are documented separately.
    assert config.budget.enabled is False
    assert config.evals.sample_rate == 0.0
    assert config.guardrails.max_repair_attempts == 1


def test_routing_observation_configuration_is_typed_and_rejects_unknown_keys():
    with pytest.raises(ValidationError, match="extra_forbidden"):
        AppConfig.model_validate({"routing_observation": {"mode": "disabled", "active": True}})


def test_credentialed_cors_configuration_rejects_wildcard_origin():
    with pytest.raises(ValidationError, match="Wildcard CORS"):
        AppConfig.model_validate({"server": {"cors_origins": ["*"]}})


def test_unknown_provider_type_is_rejected():
    with pytest.raises(ValidationError, match="literal_error"):
        AppConfig.model_validate({"providers": {"provider": {"type": "open-ai"}}})


def test_misconfigured_security_option_fails_before_application_startup(tmp_path, monkeypatch):
    monkeypatch.delenv("SENTINELGATE_CONFIG", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text("guardrails:\n  secret_acton: off\n")

    with pytest.raises(ValueError, match=r"guardrails\.secret_acton \(extra_forbidden\)"):
        load_config(str(path))


def test_kubernetes_embedded_configuration_matches_strict_schema(tmp_path, monkeypatch):
    monkeypatch.delenv("SENTINELGATE_CONFIG", raising=False)
    manifest_path = Path("deploy/kubernetes/configmap.yaml")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    path = tmp_path / "config.yaml"
    path.write_text(manifest["data"]["config.yaml"])
    assert load_config(str(path)).server.host == "0.0.0.0"
