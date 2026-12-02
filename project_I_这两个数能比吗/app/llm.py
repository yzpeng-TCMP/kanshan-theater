# -*- coding: utf-8 -*-
"""可选的模型适配器（OpenAI 兼容接口）。

模型只做一件事：把自由问法提取成字段 JSON。数字、证据和判定始终由
engine + corpus 决定，模型输出不会直接出现在回答里。

未配置密钥时返回 available()==False，服务端自动使用规则核对模式。
环境变量：
  DEMO_LLM_BASE_URL  例如 https://api.deepseek.com/v1
  DEMO_LLM_API_KEY   模型服务密钥（只留在服务端）
  DEMO_LLM_MODEL     例如 deepseek-chat
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

BASE_URL_ENV = "DEMO_LLM_BASE_URL"
API_KEY_ENV = "DEMO_LLM_API_KEY"
MODEL_ENV = "DEMO_LLM_MODEL"

SYSTEM_PROMPT = """你是一个数据引用核对助手的字段提取器。只做字段提取，禁止生成或改写数字。

用户会问一个关于 2024 年深圳地铁/轨道交通客运量的问题。两份已核材料的范围是：
- A：深圳全市轨道交通（统计公报口径）；
- B：深铁运营负责的深圳市内地铁网络，不含港铁运营线路和有轨电车。

请只输出一个 JSON 对象，不要输出解释或 Markdown。字段：
{
  "year": 2024 或 null（用户明确指定的年份；没提就 null）,
  "scope": "city" | "operator" | "ambiguous" | "other" | "unknown",
  "metric": "ridership" | "people" | "dedup" | "growth" | "daily" | "public_total" | "compare" | "attribution" | "unknown",
  "campus": false,
  "confidence": 0 到 1 的小数,
  "rationale": "不超过 30 字的判别理由"
}

判定规则：
- 只写「深圳地铁 / 轨道交通」而没说是全市还是某运营方：scope 用 "ambiguous"。
- 「深铁 / 深铁运营 / 地铁集团」：scope 用 "operator"。
- 「全市 / 深圳全市 / 整个深圳」：scope 用 "city"。
- 「港铁 / 另一家」：scope 用 "other"。
- 「多少人坐过 / 人数」：metric 用 "people"（需澄清是人次还是人数）。
- 「不同的人 / 去重 / 独立乘客」：metric 用 "dedup"。
- 「能比吗 / 相减 / 差额 / 相差」：metric 用 "compare"。
- 「能证明 / 归给 / 承担了 / 差额归谁」：metric 用 "attribution"。
- 「增长 / 同比 / 增速」：metric 用 "growth"；「日均 / 平均每天」用 "daily"；
  「公共交通 / 出行总量」用 "public_total"；其余客流问法用 "ridership"。
- 图书馆、全馆、册次、自助服务台等：campus 用 true。
"""

USER_TEMPLATE = "用户问题：%s"


def config():
    return {
        "base_url": (os.environ.get(BASE_URL_ENV) or "").strip().rstrip("/"),
        "api_key": (os.environ.get(API_KEY_ENV) or "").strip(),
        "model": (os.environ.get(MODEL_ENV) or "").strip(),
    }


def available():
    cfg = config()
    return bool(cfg["base_url"] and cfg["api_key"] and cfg["model"])


def extract(query, timeout=15):
    """返回 (fields, error)。fields 可能为 None；error 是给用户看的一句话。"""
    cfg = config()
    if not available():
        return None, "未配置模型密钥"
    url = cfg["base_url"] + "/chat/completions"
    body = {
        "model": cfg["model"],
        "temperature": 0,
        "max_tokens": 300,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_TEMPLATE % query},
        ],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg["api_key"],
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return None, "模型接口返回 HTTP %s" % exc.code
    except urllib.error.URLError as exc:
        return None, "模型接口连接失败（%s）" % getattr(exc, "reason", exc)
    except Exception as exc:  # 超时、JSON 解析等
        return None, "模型调用失败（%s）" % type(exc).__name__

    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None, "模型返回结构不符合预期"
    fields = parse_json_content(content)
    if not fields:
        return None, "模型返回不是有效 JSON"
    return normalize_fields(fields), None


def parse_json_content(content):
    if not isinstance(content, str):
        return None
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def normalize_fields(data):
    allowed_scope = {"city", "operator", "ambiguous", "other", "unknown"}
    allowed_metric = {
        "ridership",
        "people",
        "dedup",
        "growth",
        "daily",
        "public_total",
        "compare",
        "attribution",
        "unknown",
    }
    scope = data.get("scope")
    metric = data.get("metric")
    year = data.get("year")
    if not isinstance(year, int) or not (2000 <= year <= 2100):
        year = None
    confidence = data.get("confidence")
    if not isinstance(confidence, (int, float)):
        confidence = None
    else:
        confidence = max(0.0, min(1.0, float(confidence)))
    return {
        "year": year,
        "scope": scope if scope in allowed_scope else "unknown",
        "metric": metric if metric in allowed_metric else "unknown",
        "campus": bool(data.get("campus")),
        "confidence": confidence,
        "rationale": str(data.get("rationale") or "")[:80],
    }
