from __future__ import annotations

import asyncio
import os
import tempfile

import pytest
import yaml
from starlette.testclient import TestClient


def pytest_addoption(parser):
    parser.addoption(
        "--model-integration",
        action="store_true",
        help="Run tests against the pre-provisioned ONNX model cache.",
    )


def pytest_configure(config):
    env = pytest.MonkeyPatch()
    config.add_cleanup(env.undo)
    env.setenv("HF_HUB_OFFLINE", "1")
    env.setenv("SENTINELGATE_ADMIN_TOKEN", "sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF")
    if not config.getoption("--model-integration"):
        cache_dir = tempfile.TemporaryDirectory(prefix="sentinelgate-offline-model-")
        config.add_cleanup(cache_dir.cleanup)
        env.setenv("FASTEMBED_CACHE_PATH", cache_dir.name)


def pytest_collection_modifyitems(config, items):
    if config.getoption("--model-integration"):
        return
    skip_model = pytest.mark.skip(reason="model integration requires --model-integration")
    for item in items:
        if "model_integration" in item.keywords:
            item.add_marker(skip_model)


@pytest.fixture
def test_app():
    from sentinelgate.main import create_app

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as db_f:
        db_path = db_f.name

    test_config = {
        "server": {
            "host": "127.0.0.1",
            "port": 8000,
            "admin_token": "sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF",
            "cors_origins": [],
        },
        "cache": {
            "enabled": True,
            "similarity_threshold": 0.90,
            "ttl_seconds": 3600,
            "db_path": db_path,
        },
        "guardrails": {
            "pii_masking": True,
            "block_secrets": True,
            "prompt_injection_block": True,
            "context_compaction": True,
        },
        "budget": {"enabled": True, "daily_limit_usd": 10.0},
        "evals": {"enabled": True, "sample_rate": 0.0},  # Deterministic test runs
        "providers": {
            "openai": {
                "type": "openai",
                "base_url": "https://api.openai.com/v1",
                "api_keys": ["key-alpha", "key-beta"],
                "models": {
                    "gpt-4o-mini": {
                        "input_cost_per_m": 0.15,
                        "output_cost_per_m": 0.60,
                        "fallbacks": ["groq/llama-3.1-8b-instant"],
                    }
                },
            },
            "groq": {
                "type": "openai_compatible",
                "base_url": "https://api.groq.com/openai/v1",
                "api_keys": ["groq-key-1"],
                "models": {
                    "llama-3.1-8b-instant": {
                        "input_cost_per_m": 0.05,
                        "output_cost_per_m": 0.08,
                        "fallbacks": [],
                    }
                },
            },
            "anthropic": {
                "type": "anthropic",
                "base_url": "https://api.anthropic.com/v1",
                "api_keys": ["ant-key-1"],
                "models": {
                    "claude-3-5-haiku-20241022": {
                        "input_cost_per_m": 0.80,
                        "output_cost_per_m": 4.0,
                        "fallbacks": ["groq/llama-3.1-8b-instant"],
                    }
                },
            },
        },
    }

    with tempfile.NamedTemporaryFile(suffix=".yaml", mode="w", delete=False) as cfg_f:
        yaml.safe_dump(test_config, cfg_f)
        cfg_path = cfg_f.name

    app_instance = create_app(config_path=cfg_path, db_path=db_path)
    client = TestClient(
        app_instance, headers={"Authorization": "Bearer sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF"}
    )

    yield client, app_instance

    async def close_resources():
        await app_instance.state.router.close()
        await app_instance.state.workers.close()
        app_instance.state.cache.close()

    client.close()
    asyncio.run(close_resources())
    if os.path.exists(db_path):
        try:
            os.remove(db_path)
        except OSError:
            pass
    if os.path.exists(cfg_path):
        try:
            os.remove(cfg_path)
        except OSError:
            pass
