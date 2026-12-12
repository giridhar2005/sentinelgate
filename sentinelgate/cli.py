from __future__ import annotations

import argparse
import os
import sys

import uvicorn

from sentinelgate._version import __version__


def run_server(args: argparse.Namespace) -> None:
    """Run the SentinelGate ASGI gateway server."""
    if args.config:
        os.environ["SENTINELGATE_CONFIG"] = args.config
    if args.db:
        os.environ["SENTINELGATE_DB"] = args.db
    if args.demo:
        os.environ["DEMO_MODE"] = "true"

    from sentinelgate.core.config import load_config

    config = load_config(args.config or "config.yaml")
    host = args.host or config.server.host
    port = args.port or config.server.port
    demo = args.demo or os.getenv("DEMO_MODE", "").lower() == "true"
    if demo and host not in ("127.0.0.1", "localhost"):
        sys.stderr.write(
            "Error: Keyless demo mode (--demo) can only be bound to 127.0.0.1 or localhost.\n"
        )
        sys.exit(2)

    os.environ["SENTINELGATE_BIND_HOST"] = host
    os.environ["SENTINELGATE_BIND_PORT"] = str(port)

    uvicorn.run(
        "sentinelgate.main:app",
        host=host,
        port=port,
        workers=args.workers,
        log_level="info",
        proxy_headers=not demo,
        access_log=False,
    )


def cmd_validate_config(config_path: str | None = None) -> None:
    """Validate configuration file schema and provider specifications."""
    from sentinelgate.core.config import load_config

    path = config_path or os.getenv("SENTINELGATE_CONFIG") or "config.yaml"
    try:
        config = load_config(path)
        num_providers = len(config.providers)
        total_models = sum(len(p.models) for p in config.providers.values())
        print(f"\033[32m✔ Configuration '{path}' is valid.\033[0m")
        print(f"  • Server: {config.server.host}:{config.server.port}")
        print(
            f"  • Cache: {'enabled' if config.cache.enabled else 'disabled'} (threshold={config.cache.similarity_threshold}, db='{config.cache.db_path}')"
        )
        print(
            f"  • Guardrails: PII={'on' if config.guardrails.pii_masking else 'off'}, secrets={config.guardrails.secret_action}, injection={'on' if config.guardrails.prompt_injection_block else 'off'}"
        )
        print(f"  • Budget: limit=${config.budget.daily_limit_usd:.2f}/day")
        print(f"  • Providers: {num_providers} registered ({total_models} models)")
    except Exception as e:
        print(f"\033[31m✖ Configuration error in '{path}': {e}\033[0m")
        sys.exit(1)


def cmd_health(url: str = "http://127.0.0.1:8000") -> None:
    """Probe health and readiness of a running SentinelGate instance."""
    import json
    import urllib.error
    import urllib.request

    probe_url = url.rstrip("/") + "/health/ready"
    try:
        req = urllib.request.Request(probe_url, headers={"User-Agent": "SentinelGate-CLI"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode())
            print(f"\033[32m✔ Gateway at {url} is READY (HTTP {resp.status}).\033[0m")
            for sub, state in data.get("subsystems", {}).items():
                print(f"  • {sub}: {state}")
    except urllib.error.HTTPError as e:
        print(f"\033[33m▲ Gateway returned HTTP {e.code}: {e.reason}\033[0m")
        sys.exit(1)
    except Exception as e:
        print(f"\033[31m✖ Could not connect to gateway at {url}: {e}\033[0m")
        sys.exit(1)


def cmd_vacuum(db_path: str | None = None) -> None:
    """Checkpoint WAL and optimize the SQLite state database."""
    import sqlite3

    target_db = db_path or os.getenv("SENTINELGATE_DB") or "sentinelgate.db"
    if not os.path.exists(target_db):
        print(f"\033[33m▲ Database '{target_db}' does not exist yet. Run the gateway first.\033[0m")
        return

    try:
        conn = sqlite3.connect(target_db)
        cursor = conn.cursor()
        cursor.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        cursor.execute("VACUUM;")
        conn.close()
        size_kb = os.path.getsize(target_db) / 1024.0
        print(
            f"\033[32m✔ Successfully checkpointed and vacuumed '{target_db}' ({size_kb:.1f} KB).\033[0m"
        )
    except Exception as e:
        print(f"\033[31m✖ Failed to vacuum '{target_db}': {e}\033[0m")
        sys.exit(1)


def main() -> None:
    # If subcommands are passed:
    if len(sys.argv) > 1 and sys.argv[1] in ("validate-config", "health", "vacuum", "version"):
        subcmd = sys.argv[1]
        if subcmd == "validate-config":
            parser = argparse.ArgumentParser(
                prog="sentinelgate validate-config", description="Validate configuration YAML"
            )
            parser.add_argument("--config", default=None, help="Path to config.yaml")
            args = parser.parse_args(sys.argv[2:])
            cmd_validate_config(args.config)
            return
        elif subcmd == "health":
            parser = argparse.ArgumentParser(
                prog="sentinelgate health", description="Check live gateway health"
            )
            parser.add_argument(
                "--url",
                default="http://127.0.0.1:8000",
                help="Gateway URL (default: http://127.0.0.1:8000)",
            )
            args = parser.parse_args(sys.argv[2:])
            cmd_health(args.url)
            return
        elif subcmd == "vacuum":
            parser = argparse.ArgumentParser(
                prog="sentinelgate vacuum", description="Checkpoint and optimize SQLite WAL"
            )
            parser.add_argument("--db", default=None, help="Path to sentinelgate.db")
            args = parser.parse_args(sys.argv[2:])
            cmd_vacuum(args.db)
            return
        elif subcmd == "version":
            import platform

            print(
                f"SentinelGate {__version__} (Python {platform.python_version()}, {platform.system()})"
            )
            return

    # Default server runner parser (preserves 100% backward compatibility)
    parser = argparse.ArgumentParser(
        prog="sentinelgate",
        description="Single-host LLM gateway with deterministic routing, configurable caching, and SQLite usage controls.",
    )
    parser.add_argument("--host", default=None, help="Bind host (default: config server.host)")
    parser.add_argument(
        "--port", type=int, default=None, help="Bind port (default: config server.port)"
    )
    parser.add_argument("--config", default=None, help="Path to config.yaml (optional)")
    parser.add_argument("--db", default=None, help="Path to SQLite database file (optional)")
    parser.add_argument("--demo", action="store_true", help="Force zero-key sandbox mode")
    parser.add_argument(
        "--workers", type=int, default=1, help="Number of worker processes (default: 1)"
    )

    args = parser.parse_args()
    run_server(args)


if __name__ == "__main__":
    main()
