#!/usr/bin/env bash
# 一键复验：引擎/接口测试。需要 Python 3.9+ 与 pytest。
set -euo pipefail
cd "$(dirname "$0")"
echo "== 语法检查 =="
python3 -m py_compile app/corpus.py app/engine.py app/server.py app/llm.py
echo "== 单元与接口测试 =="
python3 -m pytest tests/ -q
echo "== 启动自检 =="
python3 app/server.py --port 8799 >/tmp/twonum_checks.log 2>&1 &
SERVER_PID=$!
sleep 1
curl -fsS http://127.0.0.1:8799/api/health
echo
curl -fsS -X POST http://127.0.0.1:8799/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"query":"2024 年深圳全市轨道交通客运量是多少？"}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["turn"]=="answer" and d["answer"]["headline"]=="30.97"; print("接口自检通过：", d["answer"]["sentence"])'
kill $SERVER_PID 2>/dev/null || true
echo "== 全部通过 =="
