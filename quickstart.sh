#!/usr/bin/env bash
# SentinelGate macOS 1-Click Launch Script
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

echo "⚡ Launching SentinelGate local gateway..."
echo "📍 Dashboard: http://localhost:8000/dashboard"
echo "📍 API Base:  http://localhost:8000/v1"

# Open the Obsidian dashboard in default macOS browser
(sleep 1.2 && open "http://localhost:8000/dashboard" 2>/dev/null || true) &

exec "$DIR/.venv/bin/sentinelgate" --port 8000 --demo "$@"
