#!/usr/bin/env bash
set -euo pipefail

image=${1:?usage: smoke_container.sh IMAGE}
token="sentinelgate-image-smoke"
container=$(docker run -d --network none -e "SENTINELGATE_ADMIN_TOKEN=$token" "$image")
cleanup() {
    local status=$?
    if (( status != 0 )); then
        docker logs "$container" >&2 || true
    fi
    docker rm -f -v "$container" >/dev/null
}
trap cleanup EXIT

docker exec -i "$container" python -I - "$token" <<'PY'
import json
import sys
import time
from importlib.metadata import version
from urllib.error import URLError
from urllib.request import Request, urlopen

token = sys.argv[1]
base_url = "http://127.0.0.1:8000"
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
with urlopen(f"{base_url}/health/ready", timeout=3) as response:
    assert json.load(response)["status"] == "ready"

headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
with urlopen(Request(f"{base_url}/dashboard", headers=headers), timeout=3) as response:
    assert b"SentinelGate" in response.read()

payload = {"messages": [{"role": "user", "content": "Hello"}]}
chat = Request(
    f"{base_url}/v1/chat/completions", data=json.dumps(payload).encode(), headers=headers
)
with urlopen(chat, timeout=5) as response:
    assert json.load(response)["object"] == "chat.completion"
print(f"Container {health['version']} passed offline smoke checks with ONNX ready")
PY
