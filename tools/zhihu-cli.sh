#!/bin/sh
# 知乎 CLI 包装器：为 DSH 沙箱注入 ZHIHU_ACCESS_SECRET。
# 沙箱内进程读取不到 macOS 钥匙串，直接调用 zhihu-cli 会报 AUTH_REQUIRED；
# 本脚本从用户目录的 600 权限文件读取密钥，只存在环境变量里，不进项目、不进日志。
#
# 用法：tools/zhihu-cli.sh <zhihu-cli 子命令与参数>
#   tools/zhihu-cli.sh quota
#   tools/zhihu-cli.sh search zhihu --query "..." --count 5
# 可用环境变量覆盖：ZHIHU_CLI_BIN、ZHIHU_SECRET_FILE、ZHIHU_ACCESS_SECRET。
set -eu

BIN="${ZHIHU_CLI_BIN:-$HOME/Library/Application Support/zhihu-cli/current/zhihu-cli}"
SECRET_FILE="${ZHIHU_SECRET_FILE:-$HOME/.config/zhihu-cli/access_secret}"

if [ ! -x "$BIN" ]; then
  printf '%s\n' "zhihu-cli 未安装：$BIN（先运行 skill 的 scripts/setup.sh 安装）" >&2
  exit 1
fi

if [ -z "${ZHIHU_ACCESS_SECRET:-}" ] && [ -r "$SECRET_FILE" ]; then
  ZHIHU_ACCESS_SECRET=$(cat "$SECRET_FILE")
  export ZHIHU_ACCESS_SECRET
fi

if [ -z "${ZHIHU_ACCESS_SECRET:-}" ]; then
  printf '%s\n' "未找到 Access Secret：$SECRET_FILE（或设置 ZHIHU_ACCESS_SECRET）" >&2
  exit 1
fi

exec "$BIN" "$@"
