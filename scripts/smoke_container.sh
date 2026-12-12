#!/usr/bin/env bash
set -euo pipefail

image=${1:?usage: smoke_container.sh IMAGE [PLATFORM]}
engine=${SENTINELGATE_CONTAINER_ENGINE:-docker}
platform_args=()
if [[ -n "${2:-}" ]]; then
    platform_args=(--platform "$2")
fi
token=$(openssl rand -hex 32)
volume=$("$engine" volume create "sentinelgate-smoke-$(openssl rand -hex 8)")
container=
cleanup() {
    local status=$?
    if [[ -n "$container" ]]; then
        if (( status != 0 )); then
            "$engine" logs "$container" >&2 || true
        fi
        "$engine" rm -f "$container" >/dev/null
    fi
    "$engine" volume rm "$volume" >/dev/null
}
trap cleanup EXIT

container=$("$engine" run -d "${platform_args[@]}" --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges=true --pids-limit 256 --memory 2g --cpus 2 \
    --tmpfs /tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777 \
    --mount "type=volume,source=$volume,target=/app/data" \
    -e "SENTINELGATE_ADMIN_TOKEN=$token" "$image")

probe() {
    "$engine" exec -i "$container" python -I - "$1" <<'PY'
import json
import os
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

phase = sys.argv[1]
token = os.environ["SENTINELGATE_ADMIN_TOKEN"]
base_url = "http://127.0.0.1:8000"
urlopen = build_opener(ProxyHandler({})).open
deadline = time.monotonic() + 45
while True:
    try:
        with urlopen(f"{base_url}/health", timeout=2) as response:
            health = json.load(response)
        break
    except URLError:
        if time.monotonic() >= deadline:
            raise
        time.sleep(0.5)

assert health["version"] == version("sentinelgate")
assert health["embedding_model_status"] == "ready"
with urlopen(f"{base_url}/health/live", timeout=3) as response:
    assert response.status == 200
with urlopen(f"{base_url}/health/ready", timeout=3) as response:
    assert json.load(response)["status"] == "ready"

assert os.geteuid() == 10001 and os.getegid() == 10001
mounts = {
    fields[4]: set(fields[5].split(","))
    for fields in map(str.split, Path("/proc/1/mountinfo").read_text().splitlines())
}
assert "ro" in mounts["/"] and "rw" in mounts["/app/data"]
assert {"rw", "nosuid", "nodev", "noexec"} <= mounts["/tmp"]
status = dict(line.split(":", 1) for line in Path("/proc/1/status").read_text().splitlines())
assert int(status["CapEff"], 16) == 0 and int(status["CapBnd"], 16) == 0
assert int(status["NoNewPrivs"]) == 1 and int(status["Seccomp"]) == 2
with tempfile.TemporaryFile(dir="/tmp") as temporary:
    assert temporary.write(b"container-smoke") == 15

def call(path, payload=None, *, credential=token, expected=200):
    headers = {"Authorization": f"Bearer {credential}"} if credential else {}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(base_url + path, data=data, headers=headers)
    try:
        with urlopen(request, timeout=8) as response:
            assert response.status == expected, (path, response.status, expected)
            return response.headers, response.read()
    except HTTPError as error:
        with error:
            assert error.code == expected, (path, error.code, expected)
        return {}, b""

assert b"SentinelGate" in call("/dashboard")[1]
key_name = "container-smoke"
payload = {
    "model": "openai/gpt-4o-mini",
    "messages": [{"role": "user", "content": "Hello from the isolated container"}],
    "temperature": 0,
}
chat_path = "/v1/chat/completions"
call(chat_path, payload, credential=None, expected=401)

if phase == "before":
    virtual_key = json.loads(call("/v1/keys", {"name": key_name})[1])["key"]
    call("/v1/keys", credential=virtual_key, expected=403)
    tenant_headers, _ = call(chat_path, payload, credential=virtual_key)
    assert tenant_headers["X-Cache"] == "MISS"
assert any(row["name"] == key_name for row in json.loads(call("/v1/keys")[1])["keys"])

headers, data = call(chat_path, payload)
assert headers["X-Cache"] == "MISS"
message = json.loads(data)
assert message["object"] == "chat.completion"
assert headers["X-Provider-Used"] == "openai" and message["model"] == "gpt-4o-mini"
assert "zero-key sandbox mode" in message["choices"][0]["message"]["content"]
repeat_headers, repeat_data = call(chat_path, payload)
assert repeat_headers["X-Cache-Match"] == "exact"
assert json.loads(repeat_data)["choices"] == message["choices"]

with closing(sqlite3.connect("file:/app/data/sentinelgate.db?mode=ro", uri=True)) as database:
    assert database.execute("PRAGMA quick_check").fetchone() == ("ok",)
    assert database.execute("SELECT COUNT(*) FROM provider_attempts").fetchone() == (0,)
    assert database.execute("SELECT COALESCE(SUM(spend_usd), 0) FROM daily_spend").fetchone() == (0,)
print(f"Container {health['version']} {phase} restart passed restricted smoke checks")
PY
}

stop_cleanly() {
    "$engine" stop -t 15 "$container" >/dev/null
    case $("$engine" inspect --format '{{.State.ExitCode}}' "$container") in
        0|143) ;;
        *) return 1 ;;
    esac
    test "$("$engine" logs "$container" 2>&1 | grep -Fc 'Application shutdown complete.')" = "$1"
}

probe before
stop_cleanly 1
"$engine" start "$container" >/dev/null
probe after
stop_cleanly 2
