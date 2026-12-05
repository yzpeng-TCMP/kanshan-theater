#!/bin/sh
# 容器构建阶段安装对应架构的官方 zhihu-cli 二进制（校验大小、SHA-256 与归档结构）。
set -eu

MANIFEST_URL="${ZHIHU_CLI_MANIFEST_URL:-https://developer-cdn.zhihu.com/zhihu-cli/releases/stable/manifest.json}"
TARGET_BIN="${ZHIHU_CLI_TARGET:-/usr/local/bin/zhihu-cli}"

ARCH_NAME=$(uname -m)
case "$ARCH_NAME" in
  x86_64|amd64) PLATFORM=linux-amd64 ;;
  aarch64|arm64) PLATFORM=linux-arm64 ;;
  *)
    printf '%s\n' "Unsupported Linux architecture: $ARCH_NAME" >&2
    exit 1
    ;;
esac

TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/zhihu-cli-docker.XXXXXX")
cleanup() { rm -rf -- "$TMP_DIR"; }
trap cleanup EXIT HUP INT TERM

MANIFEST_FILE="$TMP_DIR/manifest.json"
curl --fail --silent --show-error --connect-timeout 15 --max-time 60 \
  --output "$MANIFEST_FILE" "$MANIFEST_URL"

eval "$(
  python3 - "$MANIFEST_FILE" "$PLATFORM" <<'PY'
import json, shlex, sys
from urllib.parse import urlsplit

manifest_path, platform = sys.argv[1], sys.argv[2]
with open(manifest_path, "r", encoding="utf-8") as fh:
    data = json.load(fh)
assert data.get("schema_version") == 1, "unsupported manifest schema_version"
cli = data["cli"]
version = cli["latest_version"]
art = cli["artifacts"][platform]
url = art["url"]
assert url.startswith("https://"), "artifact url must use https"
assert urlsplit(url).netloc == "developer-cdn.zhihu.com", "unexpected artifact host"
print(f"LATEST_VERSION={shlex.quote(str(version))}")
print(f"ARTIFACT_URL={shlex.quote(str(url))}")
print(f"EXPECTED_SHA={shlex.quote(str(art['sha256']))}")
print(f"EXPECTED_SIZE={shlex.quote(str(art['size']))}")
PY
)"

ARCHIVE="$TMP_DIR/zhihu-cli.tar.gz"
curl --fail --silent --show-error --connect-timeout 15 --max-time 90 \
  --output "$ARCHIVE" "$ARTIFACT_URL"

ACTUAL_SIZE=$(wc -c < "$ARCHIVE" | tr -d '[:space:]')
[ "$ACTUAL_SIZE" = "$EXPECTED_SIZE" ] || { echo "Size mismatch" >&2; exit 1; }

ACTUAL_SHA=$(sha256sum "$ARCHIVE" | awk '{print $1}')
[ "$ACTUAL_SHA" = "$EXPECTED_SHA" ] || { echo "SHA-256 mismatch" >&2; exit 1; }

ARCHIVE_LIST=$(tar -tzf "$ARCHIVE")
[ "$ARCHIVE_LIST" = "zhihu-cli" ] || { echo "Unexpected archive structure" >&2; exit 1; }

mkdir -p "$(dirname "$TARGET_BIN")"
tar -xOzf "$ARCHIVE" zhihu-cli > "$TARGET_BIN"
chmod 755 "$TARGET_BIN"
"$TARGET_BIN" version
