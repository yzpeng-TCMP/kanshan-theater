#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""「这两个数能比吗？」本地 Demo 服务。

只用 Python 标准库，无第三方依赖：
    python3 app/server.py            # http://127.0.0.1:8765
    python3 app/server.py --port 8000 --host 0.0.0.0

接口：
    GET  /                      单页前端
    GET  /api/health            模式与版本
    GET  /api/corpus            已核材料、样例问法、迁移测试题面
    POST /api/analyze           {query, assumption?} 核对一句问法
    POST /api/draft             {text} 核对一段草稿
    POST /api/transfer/check    {q1_increment, q1_growth, q2, q3} 迁移测试判定
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import posixpath
import sys
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

import corpus  # noqa: E402
import engine  # noqa: E402
import llm  # noqa: E402

STATIC_DIR = os.path.join(BASE_DIR, "static")
MAX_BODY_BYTES = 64 * 1024
SERVER_VERSION = "0.1.0"
STARTED_AT = time.time()

MODEL_CACHE = {}
MODEL_CACHE_MAX = 200

ASSUMPTIONS = {"city", "operator", "dedup", "trips", "ridership", "daily", "growth", "public_total"}


def corpus_public():
    sources = {}
    for source_id, source in corpus.SOURCES.items():
        sources[source_id] = {
            "id": source["id"],
            "badge": source["badge"],
            "tone": source["tone"],
            "title": source["title"],
            "short": source["short"],
            "org": source["org"],
            "published": source["published"],
            "locator": source["locator"],
            "url": source["url"],
            "status": source["status"],
            "status_note": source["status_note"],
            "quotes": [
                {
                    "id": quote_id,
                    "text": quote["text"],
                    "highlights": quote.get("highlights", []),
                    "note": quote.get("note", ""),
                }
                for quote_id, quote in source["quotes"].items()
            ],
        }

    campus = {
        "title": corpus.CAMPUS["title"],
        "intro": corpus.CAMPUS["intro"],
        "materials": corpus.CAMPUS["materials"],
        "questions": [
            {
                "id": question["id"],
                "title": question["title"],
                "prompt": question["prompt"],
                "inputs": question.get("inputs", []),
                "options": question.get("options", []),
            }
            for question in corpus.CAMPUS["questions"]
        ],
    }

    return {
        "version": SERVER_VERSION,
        "corpus_version": corpus.CORPUS_VERSION,
        "data_cutoff": corpus.DATA_CUTOFF_LABEL,
        "today": corpus.TODAY,
        "sources": sources,
        "sample_queries": corpus.SAMPLE_QUERIES,
        "sample_draft": corpus.SAMPLE_DRAFT,
        "sample_draft_clean": corpus.SAMPLE_DRAFT_CLEAN,
        "sample_draft_note": corpus.DRAFT_SAMPLE_NOTE,
        "campus": campus,
        "method": corpus.METHOD_NOTES,
        "mode": "model" if llm.available() else "rule",
        "model_configured": llm.available(),
    }


def model_fields_for(query):
    """带缓存的模型字段提取。返回 (fields, warning)。"""
    if not llm.available():
        return None, None
    cached = MODEL_CACHE.get(query)
    if cached is not None:
        return cached, None
    fields, error = llm.extract(query)
    if error:
        return None, "模型未连接或返回异常（%s），已切换到规则核对模式；证据与判定不受影响。" % error
    if fields:
        if len(MODEL_CACHE) >= MODEL_CACHE_MAX:
            MODEL_CACHE.clear()
        MODEL_CACHE[query] = fields
    return fields, None


class DemoHandler(BaseHTTPRequestHandler):
    server_version = "TwoNumbersDemo/" + SERVER_VERSION
    protocol_version = "HTTP/1.1"

    # -- 基础输出 ---------------------------------------------------------
    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))

    def _send_bytes(self, status, content_type, data, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", data)

    def _send_error_json(self, status, message):
        self._send_json(status, {"ok": False, "error": message})

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("请求体过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            raise ValueError("请求体不是有效 JSON")
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    # -- 静态文件 ---------------------------------------------------------
    def _serve_static(self, path):
        relative = path[len("/static/") :]
        relative = posixpath.normpath(unquote(relative))
        if relative.startswith("..") or relative.startswith("/"):
            self._send_error_json(404, "未找到")
            return
        file_path = os.path.join(STATIC_DIR, relative)
        real_static = os.path.realpath(STATIC_DIR)
        real_file = os.path.realpath(file_path)
        if not (real_file == real_static or real_file.startswith(real_static + os.sep)):
            self._send_error_json(404, "未找到")
            return
        if not os.path.isfile(real_file):
            self._send_error_json(404, "未找到")
            return
        content_type = mimetypes.guess_type(real_file)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in (
            "application/javascript",
            "application/json",
            "image/svg+xml",
        ):
            content_type += "; charset=utf-8"
        with open(real_file, "rb") as handle:
            data = handle.read()
        self._send_bytes(200, content_type, data)

    # -- 路由 -------------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path in ("/", "/index.html"):
                index_path = os.path.join(STATIC_DIR, "index.html")
                with open(index_path, "rb") as handle:
                    data = handle.read()
                self._send_bytes(200, "text/html; charset=utf-8", data)
                return
            if path.startswith("/static/"):
                self._serve_static(path)
                return
            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "server_version": SERVER_VERSION,
                        "corpus_version": corpus.CORPUS_VERSION,
                        "data_cutoff": corpus.DATA_CUTOFF_LABEL,
                        "mode": "model" if llm.available() else "rule",
                        "model_configured": llm.available(),
                        "uptime_seconds": round(time.time() - STARTED_AT, 1),
                    },
                )
                return
            if path == "/api/corpus":
                self._send_json(200, {"ok": True, **corpus_public()})
                return
            self._send_error_json(404, "未找到该路径")
        except BrokenPipeError:
            pass
        except Exception:
            traceback.print_exc()
            self._send_error_json(500, "服务端异常，请查看终端日志")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/analyze":
                self._handle_analyze()
                return
            if path == "/api/draft":
                self._handle_draft()
                return
            if path == "/api/transfer/check":
                self._handle_transfer()
                return
            self._send_error_json(404, "未找到该接口")
        except ValueError as exc:
            self._send_error_json(400, str(exc))
        except BrokenPipeError:
            pass
        except Exception:
            traceback.print_exc()
            self._send_error_json(500, "服务端异常，请查看终端日志")

    # -- 业务接口 ---------------------------------------------------------
    def _handle_analyze(self):
        payload = self._read_json()
        query = payload.get("query") or ""
        if not isinstance(query, str):
            raise ValueError("query 必须是字符串")
        query = query.strip()
        if len(query) > 2000:
            raise ValueError("问题过长")
        assumption = payload.get("assumption")
        if assumption not in ASSUMPTIONS:
            assumption = None
        assumptions = []
        raw_assumptions = payload.get("assumptions")
        if isinstance(raw_assumptions, list):
            for item in raw_assumptions[:5]:
                if item in ASSUMPTIONS:
                    assumptions.append(item)

        no_choice = not assumptions and assumption is None
        model_fields, model_warning = model_fields_for(query) if no_choice else (None, None)
        result = engine.analyze(
            query,
            assumption=assumption,
            assumptions=assumptions,
            model_fields=model_fields,
        )
        if model_warning:
            result["warnings"] = [model_warning] + result.get("warnings", [])
        result["model_configured"] = llm.available()
        result["mode"] = "model" if result.get("mode") == "model" else ("rule" if not llm.available() else "rule")
        self._send_json(200, {"ok": True, **result})

    def _handle_draft(self):
        payload = self._read_json()
        text = payload.get("text") or ""
        if not isinstance(text, str):
            raise ValueError("text 必须是字符串")
        if len(text) > 8000:
            raise ValueError("草稿过长（最多 8000 字）")
        result = engine.check_draft(text)
        result["model_configured"] = llm.available()
        self._send_json(200, {"ok": True, **result})

    def _handle_transfer(self):
        payload = self._read_json()
        result = engine.transfer_check(payload)
        self._send_json(200, {"ok": True, **result})


def create_server(host="127.0.0.1", port=8765):
    server = ThreadingHTTPServer((host, port), DemoHandler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser(description="「这两个数能比吗？」本地 Demo 服务")
    parser.add_argument("--host", default=os.environ.get("DEMO_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("DEMO_PORT", "8765")))
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    host, port = server.server_address
    mode = "模型增强模式（字段提取）" if llm.available() else "规则核对模式（未配置模型密钥）"
    print("=" * 56, flush=True)
    print("这两个数能比吗？· 引数核对台", flush=True)
    print("本地地址: http://%s:%d" % (host, port), flush=True)
    print("运行模式: %s" % mode, flush=True)
    print("材料版本: %s（数据截止 %s）" % (corpus.CORPUS_VERSION, corpus.DATA_CUTOFF_LABEL), flush=True)
    print("按 Ctrl+C 停止", flush=True)
    print("=" * 56, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
