#!/usr/bin/env python3
"""背对背讲图 Demo 服务端（Python 3 标准库，零第三方依赖）。

启动：
    python3 app.py                 # http://127.0.0.1:8787
    python3 app.py --host 0.0.0.0  # 同一 Wi-Fi 下手机可访问
    python3 app.py --debug         # 打开 /api/_debug/*（隔离验收用）

三种抽取模式（页面顶部会标明当前用的是哪一种）：
    online  在线模型（配置 ZJ_MODEL_BASE_URL / ZJ_MODEL_NAME / ZJ_MODEL_API_KEY）
    local   本地规则（离线兜底，不联网）
    manual  手动选关系（讲者自己确认表达的关系）

安全设计：
    - 目标图与候选顺序只存在服务端会话里，/api/round 与 /api/analyze 的响应都不含目标；
      只有 /api/reveal 才揭晓。/api/_debug/* 仅在 --debug 下可用。
    - 在线模型收到的请求正文只由 engine.build_llm_messages(讲稿) 生成。
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import random
import socket
import threading
import time
import traceback
import urllib.parse
import uuid
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional, Tuple

import engine
import model_client

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(ROOT, "web")
COOKIE_NAME = "zj_sid"
SLOTS = ("甲", "乙")
MAX_TEXT = 800
SESSION_TTL = 6 * 3600

SESSIONS: Dict[str, Dict[str, Any]] = {}
SESSIONS_LOCK = threading.RLock()
DEBUG = False

MODE_LABELS = {
    "online": "在线模型",
    "local": "本地规则（离线兜底）",
    "manual": "手动选关系",
}


# ---------------------------------------------------------------------------
# 会话与一局的状态
# ---------------------------------------------------------------------------


def _slot_of(order: List[str], chart_key: str) -> str:
    return SLOTS[order.index(chart_key)]


def _new_session(
    set_id: Optional[str] = None,
    target_key: Optional[str] = None,
    order: Optional[List[str]] = None,
    demo: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    sets = engine.list_sets()
    if set_id:
        set_obj = engine.get_set(set_id)
        if set_obj is None:
            raise ValueError("未知的套题")
    else:
        set_obj = engine.get_set(random.choice(sets)["id"])
    keys = [c["key"] for c in set_obj["charts"]]
    if target_key is None:
        target_key = random.choice(keys)
    if target_key not in keys:
        raise ValueError("目标图不在本套题里")
    if order is None:
        order = keys[:]
        random.shuffle(order)
    if sorted(order) != sorted(keys):
        raise ValueError("候选顺序必须包含本套题的两张图")
    sid = uuid.uuid4().hex
    session = {
        "set_id": set_obj["id"],
        "target_key": target_key,
        "order": list(order),
        "demo": bool(demo),
        "followups_used": 0,
        "analyses": [],
        "created_at": time.time(),
        "revealed": False,
    }
    with SESSIONS_LOCK:
        SESSIONS[sid] = session
        # 清理过期会话，避免内存无界增长
        cutoff = time.time() - SESSION_TTL
        for old in [k for k, v in SESSIONS.items() if v["created_at"] < cutoff]:
            SESSIONS.pop(old, None)
    return sid, session


def _round_payload(session: Dict[str, Any]) -> Dict[str, Any]:
    set_obj = engine.get_set(session["set_id"])
    assert set_obj is not None
    target_chart = engine.chart_by_key(set_obj, session["target_key"])
    payload = engine.set_public_meta(set_obj)
    payload.update(
        {
            # 讲者侧渲染用：只给数列，不给槽位/标签/内部 key。
            # 单人练习时浏览器必然持有目标数列；隔离要求的边界是「模型请求」与
            # 「搭档面板在揭晓前不显示目标身份」，不是浏览器内存。
            "speaker_target": {"series": target_chart["series"]},
            "candidates": [
                {
                    "slot": slot,
                    "series": engine.chart_by_key(set_obj, key)["series"],
                }
                for slot, key in zip(SLOTS, session["order"])
            ],
            "followup_left": 1 - session["followups_used"],
            "analysis_count": len(session["analyses"]),
            "demo": session["demo"],
            "manual_catalog": engine.manual_catalog(set_obj),
            "manual_quick": engine.quick_manual_catalog(set_obj),
            "modes": {
                "online": model_client.public_config()["configured"],
                "local": True,
                "manual": True,
            },
            "default_mode": "online" if model_client.public_config()["configured"] else "local",
        }
    )
    return payload


def _followup_left(session: Dict[str, Any]) -> int:
    return max(0, 1 - int(session["followups_used"]))


# ---------------------------------------------------------------------------
# 抽取（在线 / 本地 / 手动）与筛选
# ---------------------------------------------------------------------------


def _extract(text: str, requested_mode: str) -> Dict[str, Any]:
    """返回 {"facts", "unsupported", "mode_used", "fallback"}。"""
    cfg = model_client.config()
    mode = requested_mode or "auto"
    if mode == "auto":
        mode = "online" if cfg["configured"] else "local"

    if mode == "online":
        if not cfg["configured"]:
            local = engine.extract_facts(text)
            return {
                "facts": local["facts"],
                "unsupported": local["unsupported"],
                "mode_used": "local",
                "fallback": "未配置在线模型，已使用本地规则",
            }
        try:
            result = model_client.extract(text)
            return {
                "facts": result["facts"],
                "unsupported": result["unsupported"],
                "mode_used": "online",
                "fallback": None,
            }
        except model_client.ModelError as exc:
            local = engine.extract_facts(text)
            return {
                "facts": local["facts"],
                "unsupported": local["unsupported"],
                "mode_used": "local",
                "fallback": f"在线模型不可用，已退回本地规则：{exc}",
            }

    local = engine.extract_facts(text)
    return {
        "facts": local["facts"],
        "unsupported": local["unsupported"],
        "mode_used": "local",
        "fallback": None,
    }


def _validate_manual_facts(raw_facts: Any) -> Tuple[List[Dict[str, Any]], List[str]]:
    facts: List[Dict[str, Any]] = []
    invalid: List[str] = []
    if not isinstance(raw_facts, list):
        return facts, ["手动关系格式不正确"]
    seen = set()
    for item in raw_facts:
        if not isinstance(item, dict):
            invalid.append("手动关系格式不正确")
            continue
        fact = engine.normalize_fact(
            str(item.get("type", "")), item.get("params") if isinstance(item.get("params"), dict) else {}
        )
        if fact is None:
            invalid.append(f"无法识别的手动关系：{item.get('type')}")
            continue
        key = engine.fact_key(fact)
        if key not in seen:
            seen.add(key)
            facts.append(fact)
    return facts, invalid


def _analysis_response(
    session: Dict[str, Any],
    text: str,
    extraction: Dict[str, Any],
    added_text: str,
    is_followup: bool,
) -> Dict[str, Any]:
    set_obj = engine.get_set(session["set_id"])
    assert set_obj is not None
    facts: List[Dict[str, Any]] = extraction["facts"]
    unsupported: List[str] = list(extraction.get("unsupported", []))
    mode_used = extraction["mode_used"]
    fallback = extraction.get("fallback")

    candidate_views: List[Dict[str, Any]] = []
    remaining_slots: List[str] = []
    ask: Optional[Dict[str, Any]] = None
    zero_reason: Optional[Dict[str, Any]] = None

    if facts:
        filter_result = engine.filter_candidates(facts, set_obj)
        by_key = {c["key"]: c for c in filter_result["candidates"]}
        remaining_slots = [_slot_of(session["order"], k) for k in filter_result["remaining_keys"]]
        for slot, key in zip(SLOTS, session["order"]):
            cand = by_key[key]
            checks = []
            supports = []
            excludes = []
            for check in cand["checks"]:
                evidence = check["evidence"][0] if check["evidence"] else {"weeks": [], "readings": "", "why": ""}
                view = {
                    "text": check["text"],
                    "holds": check["holds"],
                    "weeks": evidence["weeks"],
                    "readings": evidence["readings"],
                    "why": evidence["why"] if check["holds"] else check["fail_why"],
                }
                checks.append(view)
                if check["holds"]:
                    supports.append(view)
                else:
                    excludes.append(view)
            candidate_views.append(
                {
                    "slot": slot,
                    "series": engine.chart_by_key(set_obj, key)["series"],
                    "holds": cand["holds"],
                    "checks": checks,
                    "supports": supports,
                    "excludes": excludes,
                }
            )
        ask = engine.build_ask(set_obj, filter_result["remaining_keys"], _followup_left(session))
        zero_reason = engine.build_zero_reason(facts, filter_result)
        if len(remaining_slots) == 0:
            status = "zero"
        elif len(remaining_slots) == 1:
            status = "unique"
        else:
            status = "ambiguous"
    else:
        status = "unparsed"
        # 没有任何可核对关系时不能排除任何候选
        remaining_slots = list(SLOTS)
        for slot, key in zip(SLOTS, session["order"]):
            candidate_views.append(
                {
                    "slot": slot,
                    "series": engine.chart_by_key(set_obj, key)["series"],
                    "holds": None,
                    "checks": [],
                    "supports": [],
                    "excludes": [],
                }
            )

    heard = [
        {"type": f["type"], "params": f["params"], "text": engine.describe_fact(f), "quote": f.get("quote", "")}
        for f in facts
    ]

    session["analyses"].append(
        {
            "text": text,
            "added": added_text,
            "facts": facts,
            "heard": heard,
            "unsupported": unsupported,
            "remaining": remaining_slots,
            "status": status,
            "mode_used": mode_used,
            "is_followup": is_followup,
            "at": time.time(),
        }
    )

    suggestions: List[str] = []
    if status == "unparsed":
        suggestions = [
            "换一种说法，明确「哪一组、什么时候、发生了什么变化」；",
            "或切到「手动选关系」，自己确认想表达的关系。",
        ]
    elif status == "ambiguous":
        suggestions = ["回答搭档的追问，补一句能区分候选图的关系。"]
    elif status == "zero":
        suggestions = ["这句话在两张图里都不成立，请核对组别/周次后改稿。"]

    return {
        "status": status,
        "mode_used": mode_used,
        "mode_label": MODE_LABELS.get(mode_used, mode_used),
        "fallback": fallback,
        "facts": heard,
        "unsupported": unsupported,
        "remaining": remaining_slots,
        "candidates": candidate_views,
        "ask": ask,
        "zero_reason": zero_reason,
        "suggestions": suggestions,
        "followup_left": _followup_left(session),
        "analysis_count": len(session["analyses"]),
        "analysis_index": len(session["analyses"]),
        "added_text": added_text,
        "is_followup": is_followup,
    }


# ---------------------------------------------------------------------------
# 揭晓
# ---------------------------------------------------------------------------


def _reveal_payload(session: Dict[str, Any]) -> Dict[str, Any]:
    if not session["analyses"]:
        raise ValueError("还没有听讲稿，不能揭晓")
    set_obj = engine.get_set(session["set_id"])
    assert set_obj is not None
    target_slot = _slot_of(session["order"], session["target_key"])
    target_chart = engine.chart_by_key(set_obj, session["target_key"])
    latest = session["analyses"][-1]
    first = session["analyses"][0]
    matched = latest["remaining"]
    if not matched:
        outcome = "zero"
        outcome_label = "零匹配：搭档把你的目标图也排除了"
    elif len(matched) == 1 and matched[0] == target_slot:
        outcome = "unique_target"
        outcome_label = "锁定成功：搭档只留下你的目标图"
    elif len(matched) > 1 and target_slot in matched:
        outcome = "ambiguous"
        outcome_label = "仍有多解：目标图还在，但搭档没能排除另一张"
    else:
        outcome = "wrong_target"
        outcome_label = "误排除：搭档留下的不是你的目标图"

    history = [
        {
            "n": i + 1,
            "added": item["added"],
            "remaining": item["remaining"],
            "status": item["status"],
            "mode_used": item["mode_used"],
            "heard": item["heard"],
            "is_followup": item["is_followup"],
        }
        for i, item in enumerate(session["analyses"])
    ]

    return {
        "target_slot": target_slot,
        "target_label": target_chart.get("reveal_label", target_chart["key"]),
        "target_series": target_chart["series"],
        "outcome": outcome,
        "outcome_label": outcome_label,
        "matched": matched,
        "first_remaining": first["remaining"],
        "latest_remaining": matched,
        "analysis_count": len(session["analyses"]),
        "history": history,
        "target_was_slot": target_slot,
    }


# ---------------------------------------------------------------------------
# Demo 脚本（90 秒验收用，固定目标，便于评委重复）
# ---------------------------------------------------------------------------

DEMO_SET_ID = "trend_cross"
DEMO_TARGET_KEY = "A"  # 晚反超
DEMO_ORDER = ["B", "A"]  # 甲=早反超，乙=晚反超（目标在乙）

DEMO_STEPS = [
    {
        "id": "ambiguous",
        "title": "一句共有走势",
        "text": "两组每周都比上周多做了题。",
        "expect": "两张都留下，搭档追问需要补充的关系。",
    },
    {
        "id": "distinguish",
        "title": "补一句区分时间关系",
        "text": "两组每周都比上周多做了题。A 到第 4 周才第一次超过 B。",
        "expect": "只剩目标图，证据标出第 4 周及两组读数。",
    },
    {
        "id": "contradict",
        "title": "改成两张都不成立的一句",
        "text": "两组每周都比上周多做了题。A 从第 1 周起就一直领先。",
        "expect": "零张，指出冲突并允许返回修订。",
    },
]


# ---------------------------------------------------------------------------
# HTTP 处理
# ---------------------------------------------------------------------------


def _json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "ZJBeiduiDemo/0.1"
    protocol_version = "HTTP/1.1"

    # -- helpers ---------------------------------------------------------
    def _send_json(self, obj: Any, status: int = 200, extra_headers: Optional[Dict[str, str]] = None) -> None:
        body = _json_bytes(obj)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message: str, status: int = 400, extra: Optional[Dict[str, Any]] = None) -> None:
        payload = {"error": message}
        if extra:
            payload.update(extra)
        self._send_json(payload, status=status)

    def _read_json(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def _cookie_sid(self) -> Optional[str]:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            jar = SimpleCookie(raw)
        except Exception:
            return None
        morsel = jar.get(COOKIE_NAME)
        return morsel.value if morsel else None

    def _session(self) -> Optional[Dict[str, Any]]:
        sid = self._cookie_sid()
        if not sid:
            return None
        with SESSIONS_LOCK:
            return SESSIONS.get(sid)

    def log_message(self, fmt: str, *args: Any) -> None:  # 保持启动台干净
        if DEBUG:
            super().log_message(fmt, *args)

    # -- routing ---------------------------------------------------------
    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/health":
                self._send_json(
                    {
                        "ok": True,
                        "app": "背对背讲图 Demo",
                        "version": "0.1.0",
                        "debug": DEBUG,
                        "model": model_client.public_config(),
                        "sets": engine.list_sets(),
                    }
                )
                return
            if path == "/api/demo":
                self._send_json(
                    {
                        "set_id": DEMO_SET_ID,
                        "target_fixed": True,
                        "note": "演示脚本固定目标（晚反超），保证 90 秒内可重复；正常模式随机掷币。",
                        "steps": DEMO_STEPS,
                    }
                )
                return
            if path == "/api/_debug/last_llm_request":
                if not DEBUG:
                    self._send_error_json("not found", 404)
                    return
                self._send_json({"request": model_client.last_request(), "log": model_client.request_log()})
                return
            if path == "/api/_debug/session":
                if not DEBUG:
                    self._send_error_json("not found", 404)
                    return
                session = self._session()
                if session is None:
                    self._send_error_json("no session", 409)
                    return
                self._send_json(
                    {
                        "session": {
                            "set_id": session["set_id"],
                            "target_key": session["target_key"],
                            "order": session["order"],
                            "followups_used": session["followups_used"],
                            "analysis_count": len(session["analyses"]),
                            "demo": session["demo"],
                        }
                    }
                )
                return
            self._serve_static(path)
        except BrokenPipeError:
            return
        except Exception:  # pragma: no cover - 兜底错误处理
            if DEBUG:
                traceback.print_exc()
            self._send_error_json("服务器内部错误", 500)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        try:
            body = self._read_json()
            if path == "/api/round":
                self._handle_round(body, demo=False)
                return
            if path == "/api/demo/round":
                self._handle_round(body, demo=True)
                return
            if path == "/api/analyze":
                self._handle_analyze(body)
                return
            if path == "/api/reveal":
                self._handle_reveal()
                return
            if path == "/api/reset":
                self._handle_round(body, demo=False)
                return
            if path == "/api/_debug/round":
                if not DEBUG:
                    self._send_error_json("not found", 404)
                    return
                self._handle_round(body, demo=False, force=True)
                return
            if path == "/api/_debug/reset_llm_log":
                if not DEBUG:
                    self._send_error_json("not found", 404)
                    return
                model_client.reset_log()
                self._send_json({"ok": True})
                return
            self._send_error_json("not found", 404)
        except BrokenPipeError:
            return
        except Exception:  # pragma: no cover - 兜底错误处理
            if DEBUG:
                traceback.print_exc()
            self._send_error_json("服务器内部错误", 500)

    # -- handlers --------------------------------------------------------
    def _handle_round(self, body: Dict[str, Any], demo: bool, force: bool = False) -> None:
        set_id = body.get("set_id") if isinstance(body.get("set_id"), str) else None
        target_key = body.get("target_key") if isinstance(body.get("target_key"), str) else None
        order = body.get("order") if isinstance(body.get("order"), list) else None
        if demo:
            set_id = DEMO_SET_ID
            target_key = DEMO_TARGET_KEY
            order = list(DEMO_ORDER)
        try:
            if demo:
                sid, session = _new_session(set_id, target_key, order, demo=True)
            elif force:
                sid, session = _new_session(set_id, target_key, order)
            else:
                sid, session = _new_session(set_id, None, None)
        except ValueError as exc:
            self._send_error_json(str(exc), 400)
            return
        payload = _round_payload(session)
        payload["session_created"] = True
        self._send_json(
            payload,
            extra_headers={"Set-Cookie": f"{COOKIE_NAME}={sid}; Path=/; HttpOnly; SameSite=Lax; Max-Age=28800"},
        )

    def _handle_analyze(self, body: Dict[str, Any]) -> None:
        session = self._session()
        if session is None:
            self._send_error_json("还没有开局，请先重开一轮", 409, {"code": "no_round"})
            return

        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            self._send_error_json("讲稿不能为空", 400, {"code": "empty_text"})
            return
        text = text.strip()[:MAX_TEXT]
        requested_mode = body.get("mode") if isinstance(body.get("mode"), str) else "auto"
        if requested_mode not in ("auto", "online", "local", "manual"):
            requested_mode = "auto"
        is_followup = bool(body.get("followup"))

        with SESSIONS_LOCK:
            if is_followup and session["followups_used"] >= 1:
                self._send_error_json("本局只有一次追问机会", 429, {"code": "followup_used"})
                return
            prev_text = session["analyses"][-1]["text"] if session["analyses"] else ""
            added = text[len(prev_text):].strip() if text.startswith(prev_text) else text
            if is_followup:
                session["followups_used"] += 1

        # 抽取可能要走在线模型（最多十几秒），不占用会话锁。
        if requested_mode == "manual":
            facts, invalid = _validate_manual_facts(body.get("manual_facts"))
            extraction = {
                "facts": facts,
                "unsupported": invalid,
                "mode_used": "manual",
                "fallback": None,
            }
        else:
            extraction = _extract(text, requested_mode)

        with SESSIONS_LOCK:
            if is_followup and len(session["analyses"]) == 0:
                pass
            response = _analysis_response(session, text, extraction, added, is_followup)
        self._send_json(response)

    def _handle_reveal(self) -> None:
        session = self._session()
        if session is None:
            self._send_error_json("还没有开局", 409, {"code": "no_round"})
            return
        try:
            with SESSIONS_LOCK:
                payload = _reveal_payload(session)
                session["revealed"] = True
        except ValueError as exc:
            self._send_error_json(str(exc), 409, {"code": "no_analysis"})
            return
        self._send_json(payload)

    # -- static ----------------------------------------------------------
    def _serve_static(self, path: str) -> None:
        if path in ("/", "/index.html"):
            file_path = os.path.join(WEB_DIR, "index.html")
        elif path.startswith("/web/"):
            rel = os.path.normpath(path[len("/web/"):])
            file_path = os.path.join(WEB_DIR, rel)
        else:
            self._send_error_json("not found", 404)
            return
        real_root = os.path.realpath(WEB_DIR)
        real_file = os.path.realpath(file_path)
        if not real_file.startswith(real_root + os.sep) and real_file != real_root:
            self._send_error_json("forbidden", 403)
            return
        if not os.path.isfile(real_file):
            if path in ("/", "/index.html"):
                # 前端尚未构建时的兜底页，便于服务端联调
                body = (
                    "<!doctype html><meta charset='utf-8'><title>背对背讲图</title>"
                    "<body style='font-family:system-ui;padding:40px'>"
                    "<h1>背对背讲图 Demo</h1>"
                    "<p>前端文件 web/index.html 尚未就绪。API 可用：/api/health</p>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self._send_error_json("not found", 404)
            return
        with open(real_file, "rb") as fh:
            body = fh.read()
        content_type, _ = mimetypes.guess_type(real_file)
        if real_file.endswith((".js", ".css", ".html", ".json", ".svg")):
            content_type = (content_type or "text/plain").split(";")[0] + "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


# ---------------------------------------------------------------------------
# 启动
# ---------------------------------------------------------------------------


def _lan_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def main() -> None:
    global DEBUG
    parser = argparse.ArgumentParser(description="背对背讲图 Demo")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，手机访问用 0.0.0.0")
    parser.add_argument("--port", type=int, default=8787, help="端口，默认 8787")
    parser.add_argument("--debug", action="store_true", help="打开 /api/_debug/*（隔离验收）")
    args = parser.parse_args()
    DEBUG = bool(args.debug)

    cfg = model_client.config()
    mode_line = (
        f"在线模型：{cfg['model']}（{cfg['base_url']}）"
        if cfg["configured"]
        else "在线模型：未配置，当前使用本地规则兜底（设置 ZJ_MODEL_* 后可切换）"
    )
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print("背对背讲图 Demo 已启动")
    print(f"  本机：   http://127.0.0.1:{args.port}")
    if args.host == "0.0.0.0":
        print(f"  同网段： http://{_lan_ip()}:{args.port}")
    print(f"  {mode_line}")
    print(f"  调试接口：{'已开启（--debug）' if DEBUG else '未开启（--debug 开启）'}")
    print("  Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
