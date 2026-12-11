#!/usr/bin/env bash
set -euo pipefail

version='0.77.0'
checksum_file_sha='8bae635124385ea8e63dfbf5308ea30df8de6326a01be38368360b67de65977a'
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    archive="trivy_${version}_Linux-64bit.tar.gz"
    archive_sha='c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6'
    ;;
  Darwin-arm64)
    archive="trivy_${version}_macOS-ARM64.tar.gz"
    archive_sha='83a0ed9b360e31c07b9bdfed3dadea01136f83fbe3b7f6f57112b2aa033783c5'
    ;;
  *)
    echo "Unsupported Trivy host: $(uname -s)-$(uname -m)" >&2
    exit 2
    ;;
esac

cache_root="${XDG_CACHE_HOME:-${TMPDIR:-/tmp}}/sentinelgate-security-tools"
check_sha() {
  local expected="$1" file="$2"
  if command -v sha256sum >/dev/null 2>&1; then
    printf '%s  %s\n' "$expected" "$file" | sha256sum -c -
  else
    printf '%s  %s\n' "$expected" "$file" | shasum -a 256 -c -
  fi
}

tool_dir="$cache_root/trivy-$version"
mkdir -p "$tool_dir"
curl -fsSL --proto '=https' --proto-redir '=https' \
  "https://github.com/aquasecurity/trivy/releases/download/v${version}/trivy_${version}_checksums.txt" \
  -o "$tool_dir/checksums.txt"
check_sha "$checksum_file_sha" "$tool_dir/checksums.txt"
curl -fsSL --proto '=https' --proto-redir '=https' \
  "https://github.com/aquasecurity/trivy/releases/download/v${version}/${archive}" \
  -o "$tool_dir/$archive"
check_sha "$archive_sha" "$tool_dir/$archive"
tar -tzf "$tool_dir/$archive" | grep -qx 'trivy'
tar -xzf "$tool_dir/$archive" -C "$tool_dir" trivy

report="${SENTINELGATE_TRIVY_REPORT:-${tool_dir}/repository-scan.json}"
"$tool_dir/trivy" fs \
  --scanners vuln,misconfig,secret \
  --skip-dirs frontend/node_modules,.venv \
  --format json --output "$report" .
# Blocking policy: fail on HIGH/CRITICAL findings. Lower findings remain in the JSON report.
"$tool_dir/trivy" fs \
  --scanners vuln,misconfig,secret \
  --skip-dirs frontend/node_modules,.venv \
  --severity HIGH,CRITICAL --exit-code 1 .
echo "Full Trivy findings are recorded in: $report"
