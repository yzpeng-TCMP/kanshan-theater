"""在线文本模型客户端（OpenAI 兼容的 /chat/completions 接口）。

隔离要求（来自项目交接页「隔离验收」）：
- 每次请求只由 ``engine.build_llm_messages(text)`` 生成，只有固定抽取说明 + 讲稿；
- 本模块记录实际发出的请求正文（``last_request``），供验收脚本核对四次请求逐字相同；
- 目标图、候选顺序、谜底、会话对象都不经过本模块。

配置环境变量：
    ZJ_MODEL_BASE_URL   例如 https://api.deepseek.com/v1
    ZJ_MODEL_NAME       模型名，例如 deepseek-chat
    ZJ_MODEL_API_KEY    API Key（只在服务端使用，不下发前端）
    ZJ_MODEL_TIMEOUT    可选，默认 12 秒
    ZJ_MODEL_FAKE=1     可选，联调/隔离验收用：不发起真实请求，只记录请求正文
"""

from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

import engine

DEFAULT_TIMEOUT = 12.0
_MAX_LOG = 20
_REQUEST_LOG: List[Dict[str, Any]] = []


class ModelError(RuntimeError):
    """模型调用失败（超时、HTTP 错误、返回不是合法 JSON）。"""


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def config() -> Dict[str, Any]:
    fake = _env("ZJ_MODEL_FAKE") == "1"
    base_url = _env("ZJ_MODEL_BASE_URL")
    name = _env("ZJ_MODEL_NAME")
    api_key = _env("ZJ_MODEL_API_KEY")
    configured = bool(fake or (base_url and name and api_key))
    try:
        timeout = float(_env("ZJ_MODEL_TIMEOUT", str(DEFAULT_TIMEOUT)))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    return {
        "configured": configured,
        "mode": "fake" if fake else ("online" if configured else "offline"),
        "base_url": base_url,
        "model": name,
        "timeout": timeout,
    }


def public_config() -> Dict[str, Any]:
    """可安全下发给前端的配置，不含 Key / Base URL。"""
    cfg = config()
    return {
        "configured": cfg["configured"],
        "mode": cfg["mode"],
        "model": cfg["model"] if cfg["configured"] else None,
        "timeout": cfg["timeout"],
    }


def _record(url: str, body: Dict[str, Any]) -> None:
    _REQUEST_LOG.append({"url": url, "body": copy.deepcopy(body)})
    del _REQUEST_LOG[:-_MAX_LOG]


def last_request() -> Optional[Dict[str, Any]]:
    return copy.deepcopy(_REQUEST_LOG[-1]) if _REQUEST_LOG else None


def request_log() -> List[Dict[str, Any]]:
    return copy.deepcopy(_REQUEST_LOG)


def reset_log() -> None:
    _REQUEST_LOG.clear()


def _extract_json_object(content: str) -> Dict[str, Any]:
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ModelError("模型返回里没有 JSON 对象")
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ModelError(f"模型返回的 JSON 无法解析：{exc}") from exc
    if not isinstance(parsed, dict):
        raise ModelError("模型返回的 JSON 不是对象")
    return parsed


def _post_chat(url: str, api_key: str, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:  # pragma: no cover - 仅用于错误提示
            pass
        raise ModelError(f"模型接口返回 HTTP {exc.code}：{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ModelError(f"模型接口不可用：{exc}") from exc
    try:
        body = json.loads(raw)
        content = body["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise ModelError(f"模型响应结构不符合预期：{raw[:200]}") from exc
    return _extract_json_object(content)


def extract(text: str) -> Dict[str, Any]:
    """调用在线模型抽取关系，返回与本地规则相同的结构。"""
    cfg = config()
    if not cfg["configured"]:
        raise ModelError("未配置在线模型")

    messages = engine.build_llm_messages(text)
    payload = {
        "model": cfg["model"] or "fake-model",
        "messages": messages,
        "temperature": 0,
        "max_tokens": 600,
        "stream": False,
    }
    url = (cfg["base_url"] or "http://fake.local/v1").rstrip("/") + "/chat/completions"
    # 先记录请求正文：即使网络失败，隔离验收也能看到实际发出去的内容。
    _record(url, payload)

    if cfg["mode"] == "fake":
        # 测试替身：用本地规则生成一份「模型会返回」的 JSON，让隔离验收也能看到
        # 真实的候选筛选结果；请求正文仍是真实构造、真实记录的。
        local = engine.extract_facts(text)
        parsed = {
            "facts": [
                {"type": f["type"], "params": f["params"], "quote": f.get("quote", "")}
                for f in local["facts"]
            ],
            "unsupported": local["unsupported"],
        }
    else:
        parsed = _post_chat(url, _env("ZJ_MODEL_API_KEY"), payload, cfg["timeout"])

    result = engine.parse_model_facts(parsed, text)
    result["raw"] = parsed
    return result


__all__ = [
    "ModelError",
    "config",
    "public_config",
    "last_request",
    "request_log",
    "reset_log",
    "extract",
]
