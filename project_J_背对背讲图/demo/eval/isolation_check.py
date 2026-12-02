#!/usr/bin/env python3
"""隔离验收：四次模型请求正文逐字相同 + 结果可对照。

自己起一个真实子进程服务（127.0.0.1 + 空闲临时端口，不占用 8787/8790）：

    ZJ_MODEL_FAKE=1 ZJ_MODEL_NAME=fake-model \
    ZJ_MODEL_BASE_URL=http://fake.local/v1 \
    python3 app.py --port <空闲端口> --debug

`ZJ_MODEL_FAKE=1` 让 model_client 真实记录「发往模型」的请求正文但不联网，
因此不需要 Key 也能检查隔离边界。

四组 = 「目标图 A/B × 候选顺序 AB/BA」。每组依次：
  1) POST /api/_debug/reset_llm_log
  2) POST /api/_debug/round（强制目标与顺序）
  3) POST /api/analyze {"text": 同一句讲稿, "mode": "online"}
  4) GET /api/_debug/last_llm_request
  5) GET /api/_debug/session

断言：四份 request.body 的 JSON 序列化逐字相同；正文不含目标/顺序/图表数列/揭晓标签；
四次 remaining 用会话 order 映射回图 key 后一致。

输出：终端 PASS/FAIL 摘要 + `eval/isolation_report.json`（脱敏后的请求正文与对照结论）。

运行：
    cd project_J_背对背讲图/demo
    python3 eval/isolation_check.py
"""

from __future__ import annotations

import datetime
import hashlib
import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

DEMO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "isolation_report.json")

FAKE_MODEL_ENV = {
    "ZJ_MODEL_FAKE": "1",
    "ZJ_MODEL_NAME": "fake-model",
    "ZJ_MODEL_BASE_URL": "http://fake.local/v1",
}
FORBIDDEN_PORT = (8787, 8790)
STARTUP_TIMEOUT = 10.0
SET_ID = "trend_cross"
TEXT = "A 到第 4 周才第一次超过 B。"
SLOTS = ("甲", "乙")
REVEAL_LABELS = ("晚反超", "早反超", "B 晚达峰", "B 早达峰", "A 降幅更大", "B 降幅更大")


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def series_serializations(series):
    values = [int(v) for v in series]
    return [
        json.dumps(values),
        json.dumps(values, separators=(",", ":")),
        ",".join(str(v) for v in values),
        ", ".join(str(v) for v in values),
        " → ".join(str(v) for v in values),
        "、".join(str(v) for v in values),
    ]


def load_series():
    """从 data/charts.json 直接读数列，避免依赖服务进程内数据。"""
    path = os.path.join(DEMO_DIR, "data", "charts.json")
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    return [chart["series"] for set_obj in data["sets"] for chart in set_obj["charts"]]


class HttpClient:
    def __init__(self, base_url):
        self.base_url = base_url
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def request(self, path, payload=None, method=None):
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method or ("POST" if payload is not None else "GET"),
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with self.opener.open(request, timeout=20) as response:
                return response.status, response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def json(self, path, payload=None):
        status, raw = self.request(path, payload)
        if status != 200:
            raise RuntimeError(f"{path} 返回 HTTP {status}：{raw[:300]}")
        return json.loads(raw)


def wait_healthy(base_url, process):
    deadline = time.time() + STARTUP_TIMEOUT
    while time.time() < deadline:
        if process.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(base_url + "/api/health", timeout=0.5) as response:
                if response.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.05)
    return False


def start_server():
    env = dict(os.environ)
    for name in list(env):
        if name.startswith("ZJ_MODEL_"):
            env.pop(name, None)
    env.update(FAKE_MODEL_ENV)
    log_path = tempfile.mktemp(prefix="zj_isolation_server_", suffix=".log")
    for _attempt in range(3):
        port = free_port()
        if port in FORBIDDEN_PORT:
            continue
        log_file = open(log_path, "ab")
        process = subprocess.Popen(
            [sys.executable, "app.py", "--port", str(port), "--debug"],
            cwd=DEMO_DIR,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        log_file.close()
        base_url = f"http://127.0.0.1:{port}"
        if wait_healthy(base_url, process):
            return process, base_url, log_path
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
    raise RuntimeError(f"无法在空闲端口启动测试服务；服务日志：{read_log(log_path)[-2000:]}")


def read_log(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def stop_server(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def redact_body(body, secret):
    """脱敏：若 API Key 意外出现在请求正文里，替换掉。当前实现本不应出现。"""
    serialized = json.dumps(body, ensure_ascii=False)
    if secret and secret in serialized:
        serialized = serialized.replace(secret, "***REDACTED***")
        return json.loads(serialized), True
    return body, False


def main():
    checks = {}

    def record(name, passed, detail):
        checks[name] = {"passed": bool(passed), "detail": detail}

    process = None
    log_path = ""
    try:
        process, base_url, log_path = start_server()
        client = HttpClient(base_url)
        groups = []
        for target_key in ("A", "B"):
            for order in (["A", "B"], ["B", "A"]):
                client.json("/api/_debug/reset_llm_log", {})
                client.json(
                    "/api/_debug/round",
                    {"set_id": SET_ID, "target_key": target_key, "order": list(order)},
                )
                result = client.json("/api/analyze", {"text": TEXT, "mode": "online"})
                llm = client.json("/api/_debug/last_llm_request")
                session = client.json("/api/_debug/session")["session"]
                if session.get("target_key") != target_key or session.get("order") != list(order):
                    raise RuntimeError(
                        f"强制会话失败：期望 target={target_key} order={order}，实际 {session}"
                    )
                groups.append(
                    {
                        "target_key": target_key,
                        "order": list(order),
                        "request": llm.get("request"),
                        "request_log_size": len(llm.get("log") or []),
                        "analysis": result,
                        "session": session,
                    }
                )
        record("server_started", True, f"测试服务已启动：{base_url}（--debug + ZJ_MODEL_FAKE=1）")
    except Exception as exc:  # 服务/请求失败：如实记录并退出
        stop_server(process)
        report = {
            "generated_at": now_iso(),
            "script": "eval/isolation_check.py",
            "conclusion": "FAIL",
            "error": str(exc),
            "server_log_tail": read_log(log_path)[-2000:],
        }
        with open(REPORT_PATH, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print(f"[FAIL] 隔离验收无法完成：{exc}")
        print(f"报告: {os.path.relpath(REPORT_PATH, DEMO_DIR)}")
        return 1

    try:
        # 1) 请求正文逐字相同（规范化键序序列化）
        canonical = [json.dumps(g["request"]["body"], ensure_ascii=False, sort_keys=True) for g in groups]
        insertion = [json.dumps(g["request"]["body"], ensure_ascii=False) for g in groups]
        identical = len(set(canonical)) == 1 and len(set(insertion)) == 1
        record(
            "four_bodies_identical",
            identical,
            "四份 request.body 序列化逐字相同" if identical else f"出现 {len(set(canonical))} 种不同正文",
        )
        body_text = canonical[0]

        # 2) 正文只含固定抽取说明 + 讲稿
        bodies = [g["request"]["body"] for g in groups]
        first_body = bodies[0]
        keys_ok = set(first_body) == {"model", "messages", "temperature", "max_tokens", "stream"}
        messages_ok = (
            [message["role"] for message in first_body.get("messages", [])] == ["system", "user"]
            and first_body["messages"][1]["content"] == "讲者原话：" + TEXT
        )
        record(
            "body_is_fixed_schema_plus_script",
            keys_ok and messages_ok,
            f"body 键={sorted(first_body)}；user 消息=固定前缀 + 讲稿",
        )

        # 3) 正文不含目标/顺序/揭晓标签/槽位
        forbidden_fields = ('"target', '"order"', '"slot"', '"speaker_target"', '"candidates"')
        leaked_labels = [label for label in REVEAL_LABELS if label in body_text]
        leaked_fields = [field for field in forbidden_fields if field in body_text]
        leaked_slots = [slot for slot in SLOTS if slot in body_text]
        no_identity = not leaked_labels and not leaked_fields and not leaked_slots
        record(
            "body_has_no_target_order_or_identity",
            no_identity,
            "无揭晓标签/target 字段/order/slot/甲/乙"
            if no_identity
            else f"泄漏 labels={leaked_labels} fields={leaked_fields} slots={leaked_slots}",
        )

        # 4) 正文不含两组数列
        leaked_series = []
        for series in load_series():
            for group in ("A", "B"):
                for serialized in series_serializations(series[group]):
                    if serialized in body_text:
                        leaked_series.append(serialized)
        record(
            "body_has_no_chart_series",
            not leaked_series,
            "正文不含任何一组数列" if not leaked_series else f"泄漏数列 {leaked_series}",
        )

        # 5) 每次 reset 后日志只含本次请求
        log_sizes = [g["request_log_size"] for g in groups]
        record(
            "request_log_reset_each_time",
            log_sizes == [1, 1, 1, 1],
            f"reset 后每次 last_llm_request.log 长度={log_sizes}",
        )

        # 6) 请求 URL / 模式确实是 online（fake 替身）路径
        urls = [g["request"]["url"] for g in groups]
        modes = [g["analysis"]["mode_used"] for g in groups]
        record(
            "same_model_endpoint_and_mode",
            len(set(urls)) == 1 and urls[0].endswith("/chat/completions") and modes == ["online"] * 4,
            f"url={urls[0]}；mode_used={modes}",
        )

        # 7) 四次 remaining 用会话 order 映射回图 key 后一致
        mapped = []
        for group in groups:
            order = group["session"]["order"]
            keys = tuple(sorted(order[SLOTS.index(slot)] for slot in group["analysis"]["remaining"]))
            mapped.append(keys)
        remaining_consistent = len(set(mapped)) == 1
        record(
            "remaining_keys_consistent_after_slot_mapping",
            remaining_consistent,
            f"四次 remaining 映射回图 key：{mapped}",
        )

        # 8) 四次分析状态一致且为 unique
        statuses = [g["analysis"]["status"] for g in groups]
        record(
            "analysis_status_consistent",
            len(set(statuses)) == 1 and statuses[0] == "unique",
            f"四次 status={statuses}",
        )

        # ---- 报告（脱敏） ----
        api_key = (os.environ.get("ZJ_MODEL_API_KEY") or "").strip()
        requests_payload = []
        any_redacted = False
        for group in groups:
            body, redacted = redact_body(group["request"]["body"], api_key)
            any_redacted = any_redacted or redacted
            requests_payload.append(
                {
                    "target_key": group["target_key"],
                    "order": group["order"],
                    "request": {"url": group["request"]["url"], "body": body},
                    "body_sha256": hashlib.sha256(
                        json.dumps(group["request"]["body"], ensure_ascii=False, sort_keys=True).encode("utf-8")
                    ).hexdigest(),
                    "user_text": body.get("messages", [{}, {}])[1].get("content"),
                }
            )
        remaining_payload = [
            {
                "target_key": group["target_key"],
                "order": group["order"],
                "remaining_slots": group["analysis"]["remaining"],
                "remaining_keys": list(keys),
            }
            for group, keys in zip(groups, mapped)
        ]
        conclusion = "PASS" if all(item["passed"] for item in checks.values()) else "FAIL"
        report = {
            "generated_at": now_iso(),
            "script": "eval/isolation_check.py",
            "environment": {
                "set_id": SET_ID,
                "text": TEXT,
                "model": "fake（ZJ_MODEL_FAKE=1，测试替身，不联网）",
                "debug": True,
                "groups": "目标 A/B × 候选顺序 AB/BA",
            },
            "checks": checks,
            "conclusion": conclusion,
            "requests": requests_payload,
            "remaining": remaining_payload,
            "redaction": {
                "api_key_in_body": any_redacted,
                "note": "请求正文只含固定抽取说明与讲稿；不含 API Key、目标图身份、候选顺序或图表数列。",
            },
        }
        with open(REPORT_PATH, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")

        # ---- 终端摘要 ----
        print(f"隔离验收 · {now_iso()}")
        for name, item in checks.items():
            mark = "PASS" if item["passed"] else "FAIL"
            print(f"  [{mark}] {name}: {item['detail']}")
        print(f"结论: {conclusion}")
        print("四组 remaining（slot → 图 key）：")
        for item in remaining_payload:
            print(
                f"  target={item['target_key']} order={item['order']} "
                f"→ {item['remaining_slots']} / {item['remaining_keys']}"
            )
        print(f"报告已写入: {os.path.relpath(REPORT_PATH, DEMO_DIR)}")
        return 0 if conclusion == "PASS" else 1
    finally:
        stop_server(process)
        try:
            if log_path and os.path.exists(log_path):
                os.remove(log_path)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
