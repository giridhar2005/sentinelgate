#!/usr/bin/env bash
set -euo pipefail

version='1.7.12'
checksum_file_sha='433028cf0ba3c42163ea1a668dedce30fcdbe84fe912b1a5e288c006eab8a4f5'
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)
    archive="actionlint_${version}_linux_amd64.tar.gz"
    archive_sha='8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8'
    ;;
  Darwin-arm64)
    archive="actionlint_${version}_darwin_arm64.tar.gz"
    archive_sha='aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f'
    ;;
  *)
    echo "Unsupported actionlint host: $(uname -s)-$(uname -m)" >&2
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

tool_dir="$cache_root/actionlint-$version"
mkdir -p "$tool_dir"
curl -fsSL --proto '=https' --proto-redir '=https' \
  "https://github.com/rhysd/actionlint/releases/download/v${version}/actionlint_${version}_checksums.txt" \
  -o "$tool_dir/checksums.txt"
check_sha "$checksum_file_sha" "$tool_dir/checksums.txt"
curl -fsSL --proto '=https' --proto-redir '=https' \
  "https://github.com/rhysd/actionlint/releases/download/v${version}/${archive}" \
  -o "$tool_dir/$archive"
check_sha "$archive_sha" "$tool_dir/$archive"
tar -tzf "$tool_dir/$archive" | grep -qx 'actionlint'
tar -xzf "$tool_dir/$archive" -C "$tool_dir" actionlint
exec "$tool_dir/actionlint" "$@"
