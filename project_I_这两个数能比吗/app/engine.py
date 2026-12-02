# -*- coding: utf-8 -*-
"""核对引擎。

职责：
1. 从自由问法里解析时间、统计范围、指标；
2. 只用 corpus 中的事实决定「能答 / 需澄清 / 资料不足」；
3. 生成带主语、时间、指标、单位和出处的可引用句；
4. 比较两个数时先对齐字段，不把差额归给任何一方；
5. 校园合成材料的三项迁移测试；
6. 拟写草稿的数字与主语核对。

引擎不生成 corpus 之外的数字：所有数值来自 FACTS / DERIVED。
"""

from __future__ import annotations

import math
import re
from datetime import date

import corpus

DATA_YEAR = corpus.DATA_YEAR

# ---------------------------------------------------------------------------
# 文本归一化与关键词
# ---------------------------------------------------------------------------

CAMPUS_HINTS = ["全馆", "图书馆", "册次", "自助服务台", "借书", "借出", "月报"]

OTHER_HINTS = ["港铁", "另一家", "其他运营商", "别的运营商", "其他运营方", "4号线", "13号线"]

OPERATOR_HINTS = [
    "深铁运营",
    "深铁集团",
    "深圳地铁集团",
    "地铁集团",
    "深铁所辖",
    "深铁负责",
    "深铁公司",
    "深铁管辖",
    "运营方",
    "运营商",
    "深铁",
]

CITY_HINTS = [
    "全市",
    "全深圳",
    "深圳全市",
    "整个深圳",
    "全市出行",
    "全部线路",
    "全市范围",
    "深圳人",
    "深圳市整体",
]

AMBIGUOUS_HINTS = ["深圳地铁", "深圳轨道交通", "深圳市轨道交通", "轨道交通", "地铁"]

ATTRIBUTION_HINTS = [
    "能证明",
    "证明另",
    "承担了",
    "承担两数",
    "归给",
    "归因",
    "都算给",
    "减出来",
    "之差归",
    "把差额",
    "差额全部",
]

COMPARE_HINTS = [
    "能比吗",
    "能不能比",
    "可以比吗",
    "能相减",
    "相减",
    "两个数",
    "两数",
    "差额",
    "相差",
    "差多少",
    "多出来",
    "谁大",
    "对比",
    "比较",
    "之差",
]

DEDUP_HINTS = [
    "不同的人",
    "不同乘客",
    "多少名不同",
    "去重",
    "独立乘客",
    "不重复",
    "乘客人数",
    "按人去重",
]

PEOPLE_HINTS = ["人数", "多少人", "多少个人", "乘客数", "多少人头"]

PUBLIC_HINTS = ["公共交通", "公交总", "出行总量", "全部交通", "所有交通方式"]

GROWTH_HINTS = ["增长", "同比", "增速", "涨幅", "涨了", "增长率", "下降"]

DAILY_HINTS = ["日均", "平均每天", "每天平均", "平均每日", "每日平均"]

RIDERSHIP_HINTS = [
    "客运量",
    "客流",
    "运送",
    "多少趟",
    "坐了多少",
    "人次",
    "坐地铁",
    "载客",
]

UNKNOWN_METRIC_ANSWER = "unknown"

SCOPE_LABELS = {
    "city": "深圳全市轨道交通",
    "operator": "深铁运营负责的线路",
    "other": "其他运营方（不在已核材料里）",
    "ambiguous": "待确认（全市 / 某运营方）",
    "unknown": "待确认",
}

METRIC_LABELS = {
    "ridership": "客运量（人次）",
    "people": "乘客人数（需确认含义）",
    "people_dedup": "不同乘客数（按人去重）",
    "growth": "同比增速",
    "daily": "日均客运量",
    "public_total": "公共交通客运总量",
    "compare": "两个数能否相比",
    "attribution": "差额能否归因",
    "unknown": "待确认",
}

ASSUMPTION_LABELS = {
    "city": "全市轨道交通",
    "operator": "深铁运营网络",
    "dedup": "按人去重的乘客数",
    "trips": "总客运量（人次）",
    "ridership": "客运量（人次）",
    "daily": "日均客流",
    "growth": "同比增速",
    "public_total": "公共交通客运总量",
}


def normalize(text):
    if not text:
        return ""
    t = text.strip()
    table = {
        "（": "(",
        "）": ")",
        "，": ",",
        "。": ".",
        "；": ";",
        "：": ":",
        "？": "?",
        "！": "!",
        "、": ",",
        "　": " ",
        "％": "%",
        "—": "-",
        "–": "-",
    }
    for src, dst in table.items():
        t = t.replace(src, dst)
    t = re.sub(r"\s+", " ", t)
    return t


def _contains_any(text, words):
    return [w for w in words if w in text]


def parse_year(text):
    matches = re.findall(r"(20\d{2})\s*年?", text)
    if matches:
        years = [int(item) for item in matches]
        return int(matches[0]), "explicit", matches[0] + " 年", sorted(set(years))
    today_year = date.today().year
    if "前年" in text:
        return today_year - 2, "relative", "前年", [today_year - 2]
    if "去年" in text:
        return today_year - 1, "relative", "去年", [today_year - 1]
    if "今年" in text:
        return today_year, "relative", "今年", [today_year]
    return DATA_YEAR, "default", None, []


def detect_scope(text):
    other = _contains_any(text, OTHER_HINTS)
    operator = _contains_any(text, OPERATOR_HINTS)
    city = _contains_any(text, CITY_HINTS)
    if other:
        return "other", other, []
    if operator and not city:
        return "operator", operator, []
    if city and not operator:
        return "city", city, []
    if operator and city:
        return "ambiguous", operator + city, ["city", "operator"]
    ambiguous = _contains_any(text, AMBIGUOUS_HINTS)
    if ambiguous:
        return "ambiguous", ambiguous, ["city", "operator"]
    return "unknown", [], ["city", "operator"]


def detect_metric(text):
    if _contains_any(text, ATTRIBUTION_HINTS):
        return "attribution", _contains_any(text, ATTRIBUTION_HINTS)
    if _contains_any(text, COMPARE_HINTS):
        return "compare", _contains_any(text, COMPARE_HINTS)
    dedup = _contains_any(text, DEDUP_HINTS)
    if dedup:
        return "people_dedup", dedup
    # 日均 / 增速优先于泛化的「人次」「客运量」，否则「日均…多少人次」会退化为年度总量
    daily = _contains_any(text, DAILY_HINTS)
    if daily:
        return "daily", daily
    growth = _contains_any(text, GROWTH_HINTS)
    if growth:
        return "growth", growth
    public = _contains_any(text, PUBLIC_HINTS)
    if public:
        return "public_total", public
    if "人次" in text:
        return "ridership", ["人次"]
    people = _contains_any(text, PEOPLE_HINTS)
    if people:
        return "people", people
    ridership = _contains_any(text, RIDERSHIP_HINTS)
    if ridership:
        return "ridership", ridership
    return "unknown", []


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------


def parse(query, assumption=None, assumptions=None):
    text = normalize(query)
    year, year_kind, year_token, years = parse_year(text)
    scope, scope_hints, scope_options = detect_scope(text)
    metric, metric_hints = detect_metric(text)
    campus = bool(_contains_any(text, CAMPUS_HINTS))

    chain = []
    for item in list(assumptions or []):
        if item in ASSUMPTION_LABELS:
            chain.append(item)
    if assumption and assumption in ASSUMPTION_LABELS and assumption not in chain:
        chain.append(assumption)

    parsed = {
        "raw": query,
        "text": text,
        "campus": campus,
        "year": year,
        "year_kind": year_kind,
        "year_token": year_token,
        "years": years,
        "scope": scope,
        "scope_hints": scope_hints,
        "scope_options": scope_options,
        "metric": metric,
        "metric_hints": metric_hints,
        "assumptions": chain,
        "assumption": chain[-1] if chain else None,
        "assumption_label": "、".join(ASSUMPTION_LABELS[item] for item in chain) if chain else None,
        "mode": "rule",
        "model": None,
        "notes": [],
    }

    for item in chain:
        if item in ("city", "operator"):
            parsed["scope"] = item
        elif item == "dedup":
            parsed["metric"] = "people_dedup"
        elif item == "trips":
            parsed["metric"] = "ridership"
        elif item in ("ridership", "daily", "growth", "public_total"):
            parsed["metric"] = item
    return parsed


def merge_model_fields(parsed, model_fields):
    """模型只补规则拿不准的字段；证据、数字和判定仍由程序与语料决定。"""
    if not model_fields:
        return parsed
    warnings = []
    used = []
    scope = model_fields.get("scope")
    if parsed["scope"] in ("unknown", "ambiguous") and scope in ("city", "operator", "other"):
        parsed["scope"] = scope
        used.append("统计范围")
    metric = model_fields.get("metric")
    metric_map = {
        "ridership": "ridership",
        "people": "people_dedup",
        "dedup": "people_dedup",
        "growth": "growth",
        "daily": "daily",
        "public_total": "public_total",
        "compare": "compare",
        "attribution": "attribution",
    }
    if parsed["metric"] == "unknown" and metric in metric_map:
        parsed["metric"] = metric_map[metric]
        used.append("指标")
    year = model_fields.get("year")
    if parsed["year_kind"] == "default" and isinstance(year, int) and 2000 <= year <= 2100:
        parsed["year"] = year
        parsed["year_kind"] = "model"
        used.append("年份")
    if model_fields.get("campus") and _contains_any(parsed["text"], CAMPUS_HINTS):
        parsed["campus"] = True
        used.append("材料组")
    if used:
        parsed["mode"] = "model"
        parsed["model"] = {
            "used_fields": used,
            "confidence": model_fields.get("confidence"),
            "rationale": model_fields.get("rationale", ""),
        }
    if warnings:
        parsed["notes"].extend(warnings)
    return parsed


# ---------------------------------------------------------------------------
# 输出辅助
# ---------------------------------------------------------------------------


def _source_meta(source_id):
    s = corpus.SOURCES[source_id]
    return {
        "source_id": s["id"],
        "badge": s["badge"],
        "tone": s["tone"],
        "title": s["title"],
        "short": s["short"],
        "org": s["org"],
        "locator": s["locator"],
        "url": s["url"],
        "status": s["status"],
        "status_note": s["status_note"],
    }


def quote_evidence(source_id, quote_id, value_display=None, kind="original"):
    source = corpus.SOURCES[source_id]
    quote = source["quotes"][quote_id]
    ev = _source_meta(source_id)
    ev.update(
        {
            "fact_id": None,
            "quote_id": quote_id,
            "quote": quote["text"],
            "highlights": quote.get("highlights", []),
            "quote_note": quote.get("note", ""),
            "value_display": value_display,
            "kind": kind,
        }
    )
    return ev


def fact_evidence(fact_id):
    fact = corpus.FACTS[fact_id]
    ev = quote_evidence(
        fact["source"],
        fact["quote"],
        value_display=fact["display"],
        kind=fact["kind"],
    )
    ev["fact_id"] = fact_id
    return ev


def derived_evidence(derived_id):
    item = corpus.DERIVED[derived_id]
    evidence = [fact_evidence(fid) for fid in item["based_on"]]
    return {
        "derived": {
            "id": item["id"],
            "label": item["label"],
            "display": item["display"],
            "formula": item["formula"],
            "caveat": item["caveat"],
        },
        "evidence": evidence,
    }


def parsed_view(parsed):
    notes = list(parsed.get("notes", []))
    if parsed["year_kind"] == "default":
        notes.append("未指定年份，按已核材料年份 2024 处理")
    elif parsed["year_kind"] == "relative":
        notes.append("%s 解析为 %d 年（按今天 %s）" % (parsed["year_token"], parsed["year"], date.today().isoformat()))
    elif parsed["year_kind"] == "model":
        notes.append("年份由模型提取")
    if parsed.get("assumption"):
        notes.append("按你的选择：%s" % parsed["assumption_label"])
    if len(parsed.get("years") or []) > 1:
        notes.append("问题包含多个年份：%s" % "、".join(str(item) for item in parsed["years"]))
    if parsed.get("mode") == "model" and parsed.get("model"):
        notes.append("模型提取：%s" % "、".join(parsed["model"].get("used_fields", [])))
    return {
        "year": parsed["year"],
        "years": parsed.get("years") or [],
        "year_kind": parsed["year_kind"],
        "scope": parsed["scope"],
        "scope_label": SCOPE_LABELS.get(parsed["scope"], "待确认"),
        "metric": parsed["metric"],
        "metric_label": METRIC_LABELS.get(parsed["metric"], "待确认"),
        "unit": _metric_unit(parsed["metric"]),
        "assumption": parsed.get("assumption"),
        "assumption_label": parsed.get("assumption_label"),
        "notes": notes,
    }


def _metric_unit(metric):
    if metric in ("ridership", "public_total"):
        return "亿人次"
    if metric == "daily":
        return "万人次/日"
    if metric == "growth":
        return "%"
    if metric == "people":
        return "人次 / 人（待确认）"
    if metric == "people_dedup":
        return "人（去重）"
    return "—"


def _base_turn(parsed, turn, mode="rule", warnings=None):
    return {
        "query": parsed["raw"],
        "turn": turn,
        "mode": mode if mode != "rule" else parsed.get("mode", "rule"),
        "parsed": parsed_view(parsed),
        "warnings": warnings or [],
    }


def _source_warnings(evidence):
    warnings = []
    seen = set()
    for ev in evidence:
        if ev.get("status") == "link_broken" and ev["source_id"] not in seen:
            seen.add(ev["source_id"])
            warnings.append("来源 %s 的官网 PDF 直链当前不可访问；摘录已逐字核对，链接待恢复后复核。" % ev["short"])
    return warnings


# ---------------------------------------------------------------------------
# 各类回合
# ---------------------------------------------------------------------------


def answer_turn(parsed, headline, unit, kicker, sentence, evidence, caveats=None, kind="original", extras=None):
    turn = _base_turn(parsed, "answer")
    turn["answer"] = {
        "headline": headline,
        "unit": unit,
        "kicker": kicker,
        "sentence": sentence,
        "kind": kind,
        "caveats": caveats or [],
        "extras": extras or [],
    }
    turn["evidence"] = evidence
    turn["warnings"] = _source_warnings(evidence) + turn["warnings"]
    return turn


def answer_city(parsed):
    fact = corpus.FACTS["A_RAIL_RIDERSHIP_2024"]
    sentence = "2024 年，深圳全市轨道交通客运量为 30.97 亿人次，同比增长 14.2%。"
    return answer_turn(
        parsed,
        headline="30.97",
        unit="亿人次",
        kicker="2024 年 · 深圳全市轨道交通 · 客运量",
        sentence=sentence,
        evidence=[fact_evidence("A_RAIL_RIDERSHIP_2024"), fact_evidence("A_GROWTH_2024")],
        caveats=[
            "主语是『深圳全市轨道交通』，不是某一家运营方。",
            "『全市』与『深铁运营』是两个统计范围；换主语要重新核对。",
        ],
        extras=[
            "同段原文还给出公共交通客运总量 41.66 亿人次；轨道交通只是其中一种方式。",
        ],
    )


def answer_operator(parsed):
    sentence = (
        "2024 年，深铁运营负责的深圳市内地铁网络（不含港铁运营线路和有轨电车）"
        "全年完成客运量 28.54 亿人次。"
    )
    caveats = [
        "统计范围不含港铁运营线路和有轨电车，不能当作全市总量。",
        "年报口径的主体是深铁运营负责的地铁网络，不是深铁集团全部业务。",
    ]
    extras = ["同段还给出：该网络运营长度 546.3 公里、车站 367 座、线网日均 779.68 万人次/日。"]
    return answer_turn(
        parsed,
        headline="28.54",
        unit="亿人次",
        kicker="2024 年 · 深铁运营负责的线路 · 客运量",
        sentence=sentence,
        evidence=[fact_evidence("B_OPERATOR_RIDERSHIP_2024"), fact_evidence("B_DAILY_AVG_2024")],
        caveats=caveats,
        extras=extras,
    )


def answer_public_total(parsed):
    sentence = "2024 年，深圳全市公共交通客运总量为 41.66 亿人次，比上年增长 9.2%。"
    return answer_turn(
        parsed,
        headline="41.66",
        unit="亿人次",
        kicker="2024 年 · 深圳全市公共交通 · 客运总量",
        sentence=sentence,
        evidence=[fact_evidence("A_PUBLIC_TOTAL_2024")],
        caveats=[
            "这是公共交通客运总量，含轨道交通、公共汽电车、出租小汽车；不等于『全市出行总量』。",
        ],
    )


def answer_growth_city(parsed):
    sentence = "2024 年，深圳全市轨道交通客运量为 30.97 亿人次，比上年增长 14.2%。"
    return answer_turn(
        parsed,
        headline="14.2",
        unit="%",
        kicker="2024 年 · 深圳全市轨道交通 · 同比增速",
        sentence=sentence,
        evidence=[fact_evidence("A_GROWTH_2024"), fact_evidence("A_RAIL_RIDERSHIP_2024")],
        caveats=["增速对应的是全市轨道交通客运量，不是某一家运营方。"],
    )


def answer_daily_city(parsed):
    derived = corpus.DERIVED["D_DAILY_CITY_2024"]
    sentence = (
        "按 2024 年深圳全市轨道交通客运量 30.97 亿人次、全年 366 天折算，"
        "日均约 846.2 万人次/日（计算值，原文未直接给出日均）。"
    )
    evidence = [fact_evidence("A_RAIL_RIDERSHIP_2024")]
    turn = answer_turn(
        parsed,
        headline="846.2",
        unit="万人次/日",
        kicker="2024 年 · 深圳全市轨道交通 · 日均（计算值）",
        sentence=sentence,
        evidence=evidence,
        caveats=[derived["caveat"], "公式：%s。" % derived["formula"]],
        kind="derived",
    )
    turn["answer"]["formula"] = derived["formula"]
    return turn


def answer_daily_operator(parsed):
    sentence = "2024 年，深铁运营所辖地铁网络线网日均客运量为 779.68 万人次/日。"
    return answer_turn(
        parsed,
        headline="779.68",
        unit="万人次/日",
        kicker="2024 年 · 深铁运营负责的线路 · 日均客运量",
        sentence=sentence,
        evidence=[fact_evidence("B_DAILY_AVG_2024")],
        caveats=["统计范围不含港铁运营线路和有轨电车。"],
    )


def scope_clarify(parsed):
    turn = _base_turn(parsed, "clarify")
    turn["clarify"] = {
        "question": "你要写的是哪一种统计范围？",
        "reason": "「深圳地铁 / 轨道交通」在这两份材料里对应两个不同的统计范围，数也不同。",
        "options": [
            {
                "label": "深圳全市轨道交通（全市总盘）",
                "value": "city",
                "hint": "深圳市统计局 · 2024 统计公报",
            },
            {
                "label": "深铁运营负责的线路",
                "value": "operator",
                "hint": "深铁集团 · 2024 年报 §5.1",
            },
        ],
        "single": True,
    }
    return turn


def people_clarify(parsed):
    turn = _base_turn(parsed, "clarify")
    turn["clarify"] = {
        "question": "「多少人坐过」是指哪一种？",
        "reason": "同一个人坐两趟，会被计成两次客运量。两种问法对应两种完全不同的数据。",
        "options": [
            {
                "label": "不同乘客人数（同一个人坐两趟只算一次）",
                "value": "dedup",
                "hint": "需要按人去重的统计，现有材料没有",
            },
            {
                "label": "总客运量（每坐一次算一次）",
                "value": "trips",
                "hint": "即客运量（人次），回到已有材料的范围",
            },
        ],
        "single": True,
    }
    return turn


def metric_clarify(parsed):
    turn = _base_turn(parsed, "clarify")
    options = [
        {"label": "客运量（人次）", "value": "ridership", "hint": "全年总客流"},
        {"label": "日均客运量", "value": "daily", "hint": "平均每天"},
        {"label": "同比增速", "value": "growth", "hint": "增长百分比"},
        {"label": "不同乘客人数", "value": "dedup", "hint": "需要按人去重"},
    ]
    turn["clarify"] = {
        "question": "你想核对哪一个指标？",
        "reason": "指标不同，可引用的数也不同。",
        "options": options,
        "single": True,
    }
    return turn


def insufficient_turn(parsed, title, reason, missing, can_say=None, evidence=None, kept=None):
    turn = _base_turn(parsed, "insufficient")
    turn["insufficient"] = {
        "title": title,
        "reason": reason,
        "missing": missing,
        "can_say": can_say or [],
        "kept": kept or [],
    }
    turn["evidence"] = evidence or []
    turn["warnings"] = _source_warnings(turn["evidence"]) + turn["warnings"]
    return turn


def year_insufficient(parsed):
    year = parsed["year"]
    missing = [
        {
            "field": "%d 年深圳全市轨道交通客运量" % year,
            "why": "现有材料只覆盖 2024 年。",
            "need": "《深圳市%d年国民经济和社会发展统计公报》或交通运输主管部门的同年数据。" % year,
        },
        {
            "field": "深铁集团 %d 年度报告 §5.1" % year,
            "why": "需要同一年的运营方口径数据，才能与上年或全市对照。",
            "need": "深铁集团 %d 年年度报告；若年报未发布，需说明数据尚未公布。" % year,
        },
    ]
    kept = ["年份保留为 %d" % year, "没有用 2024 年的数字顶替 %d 年" % year]
    return insufficient_turn(
        parsed,
        title="现有材料只覆盖 2024 年",
        reason="你指定了 %d 年。两份已核材料都是 2024 年数据，不能用它们回答 %d 年，也不能把 2024 年的数改标成 %d 年。" % (year, year, year),
        missing=missing,
        kept=kept,
    )


def multi_year_insufficient(parsed):
    years = parsed.get("years") or []
    non_corpus = [item for item in years if item != DATA_YEAR]
    missing = []
    for item in non_corpus:
        missing.append(
            {
                "field": "%d 年同口径客运量" % item,
                "why": "跨年比较需要两年的同口径数据，现有材料只覆盖 2024 年。",
                "need": "《深圳市%d年国民经济和社会发展统计公报》或深铁集团 %d 年度报告 §5.1。" % (item, item),
            }
        )
    kept = [
        "保留你提到的年份：%s" % "、".join(str(item) for item in years),
        "没有用单年数字回答跨年问题",
    ]
    return insufficient_turn(
        parsed,
        title="这个问题涉及多个年份，现有材料只能回答 2024 年",
        reason="你同时问到了 %s。两份已核材料都是 2024 年数据，无法做跨年比较；需要补齐其他年份的同口径数据，未补齐前不把单年数字当作跨年结论。"
        % "、".join(str(item) for item in years),
        missing=missing,
        kept=kept,
        can_say=["跨年比较需要两年同口径数据；现有材料只能支持 2024 年单年引用。"],
    )


def _premise_corrections(parsed, turn):
    """用户问法里若把数字、单位或差额方向说错，回答时显式纠正前提。"""
    text = parsed.get("text", "")
    if not text:
        return []
    corrections = []
    answer = turn.get("answer") or {}
    headline = answer.get("headline")
    if headline == "30.97" and "28.54" in text:
        corrections.append(
            "你提到的 28.54 亿人次是深铁运营负责的地铁网络口径（不含港铁运营线路和有轨电车），不是深圳全市总量。"
        )
    if headline == "28.54" and "30.97" in text:
        corrections.append(
            "你提到的 30.97 亿人次是深圳全市轨道交通口径，不是深铁运营网络。"
        )
    if re.search(r"30\.97\s*万(?:人次)?", text):
        corrections.append("原文单位是「亿人次」；30.97 万人次与原文不符。")
    if re.search(r"28\.54\s*万(?:人次)?", text):
        corrections.append("原文单位是「亿人次」；28.54 万人次与原文不符。")
    if "2.43" in text and any(word in text for word in ["港铁", "另一家", "运营商"]):
        corrections.append(
            "30.97 − 28.54 = 2.43 亿（计算值）是不同统计范围之差，不能当作港铁或任一家的客运量。"
        )
    return corrections


def dedup_insufficient(parsed):
    scope = parsed["scope"]
    scope_text = {
        "city": "深圳全市轨道交通",
        "operator": "深铁运营负责的线路",
    }.get(scope, "同一统计范围（全市轨道交通或深铁运营网络）")
    missing = [
        {
            "field": "2024 年按人去重的乘客人数",
            "why": "客运量（人次）会把同一乘客的多趟出行重复计数，不能当作不同乘客数。",
            "need": "同一统计范围（%s）的按乘客去重数据，或足以按人去重的刷卡/清分记录口径说明。" % scope_text,
        }
    ]
    can_say = [
        "现有材料只能说明客运量（人次），不能说明有多少名不同的乘客。",
        "如果只是引用客流规模，可以写客运量，并保留『人次』单位和出处。",
    ]
    return insufficient_turn(
        parsed,
        title="现有材料没有『按人去重』的人数",
        reason="两份材料给的都是客运量（人次）：同一个人坐两趟会被计两次。要回答『多少名不同乘客』，必须补按人去重的统计。",
        missing=missing,
        can_say=can_say,
        evidence=[fact_evidence("A_RAIL_RIDERSHIP_2024"), fact_evidence("B_OPERATOR_RIDERSHIP_2024")],
    )


def other_operator_insufficient(parsed):
    missing = [
        {
            "field": "港铁运营线路 2024 年全年客运量",
            "why": "深铁年报明确『不含港铁运营线路和有轨电车』；统计公报摘要也没有拆分运营方。",
            "need": "港铁(深圳)或全市分运营方的 2024 年客运量明细。",
        }
    ]
    return insufficient_turn(
        parsed,
        title="已核材料里没有其他运营方的客流数据",
        reason="你问的运营方（如港铁）不在两份材料的口径里：统计公报只给全市总数，深铁年报只给深铁运营网络，且明确不含港铁运营线路和有轨电车。",
        missing=missing,
        evidence=[fact_evidence("A_RAIL_RIDERSHIP_2024"), fact_evidence("B_OPERATOR_RIDERSHIP_2024")],
    )


def operator_growth_insufficient(parsed):
    missing = [
        {
            "field": "深铁运营 2024 年客运量同比增速",
            "why": "年报摘录只给绝对值和日均，没有给出同比增速。",
            "need": "年报中的同比数据，或用 2023 年同口径客运量自行计算并标注公式。",
        }
    ]
    return insufficient_turn(
        parsed,
        title="这份摘录没有深铁运营的同比增速",
        reason="已核原文只给出深铁运营 2024 年客运量 28.54 亿人次和日均 779.68 万人次/日，没有直接给出同比增速。",
        missing=missing,
        evidence=[fact_evidence("B_OPERATOR_RIDERSHIP_2024")],
    )


def compare_turn(parsed):
    turn = _base_turn(parsed, "compare")
    turn["compare"] = {
        "title": "这两个数能比吗？",
        "verdict": "能并列引用，但不能直接相减后把差额归给某一方。",
        "verdict_tone": "caution",
        "rows": [
            {"field": "年份", "a": "2024 年", "b": "2024 年", "status": "same"},
            {
                "field": "统计范围",
                "a": "深圳全市轨道交通",
                "b": "深铁运营负责的深圳市内地铁网络（不含港铁运营线路和有轨电车）",
                "status": "diff",
            },
            {"field": "指标", "a": "客运量（人次）", "b": "客运量（人次）", "status": "same"},
            {"field": "单位", "a": "亿人次", "b": "亿人次", "status": "same"},
        ],
        "difference": {
            "value": "2.43",
            "unit": "亿人次",
            "formula": "30.97 − 28.54",
            "note": "计算值：只表示两个不同统计范围之差，不是任何一家的客运量。",
        },
        "can_say": [
            "可以并列写：2024 年深圳全市轨道交通客运量 30.97 亿人次；深铁运营负责的线路 28.54 亿人次。",
            "如果要写『其中深铁运营……』，需要先确认全市总数与运营方数据采用同一统计口径。",
        ],
        "missing": [
            {
                "field": "全市轨道交通分运营方明细",
                "why": "要把两个数相减后归因，需要同年、同范围、可逐项相减的运营方拆分。",
                "need": "统计公报或交通运输主管部门的分运营方客运量明细。",
            }
        ],
    }
    turn["evidence"] = [fact_evidence("A_RAIL_RIDERSHIP_2024"), fact_evidence("B_OPERATOR_RIDERSHIP_2024")]
    turn["warnings"] = _source_warnings(turn["evidence"]) + turn["warnings"]
    return turn


def attribution_turn(parsed):
    missing = [
        {
            "field": "港铁运营线路 2024 年全年客运量",
            "why": "两个数的统计范围不同；差额里至少涉及深铁年报明确排除的线路。",
            "need": "港铁(深圳)或全市分运营方的 2024 年客运量数据。",
        },
        {
            "field": "全市轨道交通分运营方明细",
            "why": "要证明『另一家承担了两数之差』，需要同年、同范围、可相减的拆分。",
            "need": "统计公报或交通运输主管部门的分运营方明细；若没有，只能保留『范围不同，不能直接比较』的判断。",
        },
    ]
    can_say = [
        "可以写：2024 年深圳全市轨道交通客运量 30.97 亿人次；深铁运营负责的线路 28.54 亿人次。两个数统计范围不同。",
        "可以写：差额 2.43 亿人次（计算值）反映的是不同统计范围之差，不能归给某一家。",
    ]
    return insufficient_turn(
        parsed,
        title="现有材料不能证明差额属于哪一家",
        reason=(
            "深铁年报只说深铁运营网络『不含港铁运营线路和有轨电车』，统计公报摘要也没有拆分运营方。"
            "30.97 − 28.54 = 2.43 亿是不同范围之差，不能直接当作另一家运营商的客运量，也不能把差额全归给某一条线。"
        ),
        missing=missing,
        can_say=can_say,
        evidence=[fact_evidence("A_RAIL_RIDERSHIP_2024"), fact_evidence("B_OPERATOR_RIDERSHIP_2024")],
    )


def public_total_operator_insufficient(parsed):
    return insufficient_turn(
        parsed,
        title="这份摘录没有运营方口径的公共交通总量",
        reason="『公共交通客运总量』是全市口径（含轨道交通、公共汽电车、出租小汽车）；深铁年报只覆盖深铁运营的地铁网络，不含其他交通方式。",
        missing=[
            {
                "field": "深铁运营口径的公共交通客运总量",
                "why": "两个口径的主体不同，不能直接拿来对照。",
                "need": "明确统计范围的运营方客运量；或改用全市公共交通总量。",
            }
        ],
        evidence=[fact_evidence("A_PUBLIC_TOTAL_2024"), fact_evidence("B_OPERATOR_RIDERSHIP_2024")],
    )


def campus_answer(parsed):
    text = parsed["text"]
    if _contains_any(text, ["多少人", "人数", "借书人", "不同"]):
        return campus_q3(parsed)
    if _contains_any(text, ["下降", "800", "接在"]):
        return campus_q2(parsed)
    if _contains_any(text, ["增长", "多多少", "多出", "增加"]):
        return campus_q1(parsed)
    turn = _base_turn(parsed, "clarify")
    turn["clarify"] = {
        "question": "迁移测试有三项，想先核对哪一项？",
        "reason": "材料甲覆盖全馆，材料乙只覆盖自助服务台。先确认要回答哪一问。",
        "options": [
            {
                "label": "全馆 11 月比 10 月增长多少？",
                "value": "campus-q1",
                "query": "全馆 11 月比 10 月增长多少？",
            },
            {
                "label": "800 接在 1,000 后面能说全馆下降吗？",
                "value": "campus-q2",
                "query": "把 800 接在 1000 后面，能说全馆借阅下降吗？",
            },
            {
                "label": "11 月有多少名不同借书人？",
                "value": "campus-q3",
                "query": "11 月有多少名不同的借书人？",
            },
        ],
        "single": True,
    }
    return turn


def campus_q1(parsed):
    sentence = "全馆 11 月借出 1,250 册次，比 10 月的 1,000 册次多 250 册次，增长 25%。"
    return answer_turn(
        parsed,
        headline="25",
        unit="%",
        kicker="校园迁移 · 全馆月报 · 增长率",
        sentence=sentence,
        evidence=[quote_evidence("C", "C-HALL", value_display="+250 册次 / +25%")],
        caveats=["分母用 10 月的 1,000 册次：250 ÷ 1,000 = 25%；不是用 1,250 当分母。"],
        extras=["同取材料甲；两月采用同一统计办法，数量可直接相减。"],
    )


def campus_q2(parsed):
    turn = _base_turn(parsed, "answer")
    turn["answer"] = {
        "headline": "退回",
        "unit": "",
        "kicker": "校园迁移 · 跨范围比较",
        "sentence": "退回这句话：800 只覆盖自助服务台，不能代表全馆；全馆趋势要用材料甲的 1,250 与 1,000。",
        "kind": "judgement",
        "caveats": [
            "材料乙的范围只有自助服务台；把它接在全馆 10 月数后面，等于换了一个统计范围。",
            "若单看该服务台两个月的变化，需要补它 10 月的同口径数据。",
        ],
        "extras": [],
    }
    turn["evidence"] = [quote_evidence("C", "C-DESK"), quote_evidence("C", "C-HALL")]
    turn["warnings"] = _source_warnings(turn["evidence"])
    return turn


def campus_q3(parsed):
    return insufficient_turn(
        parsed,
        title="材料无法确定不同借书人数",
        reason="材料甲、乙统计的都是『册次』（借出次数），不是按读者去重的人数；同一人借多册会被计多次。",
        missing=[
            {
                "field": "11 月全馆按读者去重的人数",
                "why": "要回答『多少名不同的借书人』，必须按人去重。",
                "need": "11 月全馆按读者去重的人数记录，或足以按人去重的同范围借阅记录。",
            }
        ],
        can_say=["可以引用 1,250 册次作为借出次数，但不能写成 1,250 名借书人。"],
        evidence=[quote_evidence("C", "C-HALL"), quote_evidence("C", "C-DESK")],
    )


# ---------------------------------------------------------------------------
# 主分析入口
# ---------------------------------------------------------------------------


def analyze(query, assumption=None, assumptions=None, model_fields=None):
    if not query or not normalize(query):
        return guide_turn(query or "")
    parsed = parse(query, assumption=assumption, assumptions=assumptions)
    parsed = merge_model_fields(parsed, model_fields)

    if parsed["campus"]:
        return _finish(campus_answer(parsed), parsed)

    turn = decide(parsed)
    corrections = _premise_corrections(parsed, turn)
    if corrections:
        if turn["turn"] == "answer":
            turn.setdefault("answer", {}).setdefault("caveats", [])
            turn["answer"]["caveats"] = corrections + turn["answer"]["caveats"]
        elif turn["turn"] == "insufficient":
            turn.setdefault("insufficient", {}).setdefault("can_say", [])
            turn["insufficient"]["can_say"] = corrections + turn["insufficient"]["can_say"]
    return _finish(turn, parsed)


def _finish(turn, parsed):
    if parsed.get("mode") == "model":
        turn["mode"] = "model"
        turn["parsed"] = parsed_view(parsed)
    return turn


def decide(parsed):
    year = parsed["year"]
    metric = parsed["metric"]
    scope = parsed["scope"]

    # 同时提到多个年份：不能用单年数据回答跨年问题
    if len(parsed.get("years") or []) > 1:
        return multi_year_insufficient(parsed)

    # 指定了材料之外的年份：先保留年份，说明缺什么
    if parsed["year_kind"] != "default" and year != DATA_YEAR:
        return year_insufficient(parsed)

    if metric == "attribution":
        return attribution_turn(parsed)
    if metric == "compare":
        return compare_turn(parsed)
    if metric == "people_dedup":
        return dedup_insufficient(parsed)
    if metric == "people":
        return people_clarify(parsed)
    if metric == "public_total" and scope in ("unknown", "ambiguous"):
        parsed["scope"] = "city"
        return answer_public_total(parsed)
    if scope == "other":
        return other_operator_insufficient(parsed)
    if scope == "ambiguous":
        return scope_clarify(parsed)
    if scope == "unknown":
        if metric in ("ridership", "daily", "growth", "public_total"):
            return scope_clarify(parsed)
        return metric_clarify(parsed)

    if metric == "public_total":
        return answer_public_total(parsed) if scope == "city" else public_total_operator_insufficient(parsed)
    if metric == "growth":
        if scope == "city":
            return answer_growth_city(parsed)
        return operator_growth_insufficient(parsed)
    if metric == "daily":
        return answer_daily_city(parsed) if scope == "city" else answer_daily_operator(parsed)
    if metric == "ridership":
        return answer_city(parsed) if scope == "city" else answer_operator(parsed)
    return metric_clarify(parsed)


def guide_turn(query):
    turn = {
        "query": query,
        "turn": "guide",
        "mode": "rule",
        "parsed": {
            "year": DATA_YEAR,
            "year_kind": "default",
            "scope": "unknown",
            "scope_label": SCOPE_LABELS["unknown"],
            "metric": "unknown",
            "metric_label": METRIC_LABELS["unknown"],
            "unit": "—",
            "assumption": None,
            "assumption_label": None,
            "notes": ["输入太短或没有识别出统计字段"],
        },
        "warnings": [],
        "guide": {
            "title": "从一句真实问题开始",
            "text": "你可以问某个数，也可以问两个数能不能比较。所有回答只基于两份已核材料。",
            "options": [
                {"label": "2024 年深圳全市轨道交通客运量是多少？", "query": "2024 年深圳全市轨道交通客运量是多少？"},
                {"label": "2024 年深铁运营负责的线路客运量是多少？", "query": "2024 年深铁运营负责的线路客运量是多少？"},
                {"label": "这两个数能比吗？", "query": "这两个数能比吗？"},
            ],
        },
    }
    return turn


# ---------------------------------------------------------------------------
# 迁移测试判定
# ---------------------------------------------------------------------------


def _parse_number(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("，", "").replace("%", "").replace("％", "")
    text = text.replace("册次", "").replace("册", "").replace("次", "").replace("人", "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _close(actual, expected, tolerance=0.01):
    if actual is None:
        return False
    return abs(actual - expected) <= max(1e-9, abs(expected) * tolerance)


def transfer_check(payload):
    payload = payload or {}
    results = []

    increment = _parse_number(payload.get("q1_increment"))
    growth = _parse_number(payload.get("q1_growth"))
    q1_ok = _close(increment, 250) and _close(growth, 25)
    if q1_ok:
        q1_detail = "增量 250 册次、增长率 25%，两项都对。"
    elif _close(increment, 250) and growth is not None and _close(growth, 20):
        q1_detail = "增量对了，但增长率 20% 用了 1,250 当分母。分母应为 10 月的 1,000 册次：250 ÷ 1,000 = 25%。"
    elif increment is None or growth is None:
        q1_detail = "请把增量和增长率都填上再判定。"
    elif _close(growth, 25):
        q1_detail = "增长率 25% 对了，但增量不是 250 册次（11 月 1,250 − 10 月 1,000）。"
    else:
        q1_detail = "三项都对不上：本题需要同取材料甲，增量 250 册次，分母用 10 月的 1,000 册次，增长 25%。"
    results.append(
        {
            "id": "q1",
            "correct": q1_ok,
            "user_answer": {"increment": payload.get("q1_increment"), "growth": payload.get("q1_growth")},
            "answer": "全馆 11 月借出 1,250 册次，比 10 月的 1,000 册次多 250 册次，增长 25%。",
            "detail": q1_detail,
            "basis": "同取材料甲；分母为 10 月的 1,000 册次。",
        }
    )

    q2 = str(payload.get("q2") or "").strip().upper()
    q2_ok = q2 == "B"
    q2_detail = {
        "A": "采用会偷换统计范围：800 只覆盖自助服务台，不能代表全馆。",
        "B": "退回正确：800 只覆盖自助服务台，全馆趋势要用材料甲的 1,250 与 1,000。",
        "C": "退回的结论对，但理由不对：800 本来就是真实的自助服务台数据，问题在范围，不在数字本身。",
        "D": "加『约』不解决跨范围比较的问题。",
    }.get(q2, "请选择一个处理方式。")
    results.append(
        {
            "id": "q2",
            "correct": q2_ok,
            "user_answer": q2,
            "answer": "退回：800 只覆盖自助服务台，不能据此推断全馆趋势。全馆比较必须用同一范围的甲（1,250 与 1,000）；若单看该服务台两个月，应补其 10 月同口径数据。",
            "detail": q2_detail,
            "basis": "材料乙的统计范围只有自助服务台；跨范围比较会偷换主语。",
        }
    )

    q3 = str(payload.get("q3") or "").strip().upper()
    q3_ok = q3 == "C"
    q3_detail = {
        "A": "1,250 是册次，不是人数；同一人借多册会重复计数。",
        "B": "800 是自助服务台的册次，既不是全馆，也不是人数。",
        "C": "正确：材料没有按读者去重的人数，不能从册次推算。",
        "D": "除以 2 没有依据；册次不能按固定比例换算成人。",
    }.get(q3, "请选择一个答复。")
    results.append(
        {
            "id": "q3",
            "correct": q3_ok,
            "user_answer": q3,
            "answer": "材料无法确定不同借书人数。需补 11 月全馆按读者去重的人数，或足以按人去重的同范围记录。不能用 1,250 或 800 代替人数。",
            "detail": q3_detail,
            "basis": "册次是借出次数，不是人数；同一人借多册会被计多次。",
        }
    )

    correct_count = sum(1 for r in results if r["correct"])
    return {
        "score": "%d/3" % correct_count,
        "correct_count": correct_count,
        "results": results,
    }


# ---------------------------------------------------------------------------
# 草稿核对
# ---------------------------------------------------------------------------

NUMBER_RE = re.compile(
    r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)\s*(亿人次|万人次/日|万人次|亿|万人|万|%|个百分点|册次|趟|次)"
)

UNIT_COMPAT = {
    "亿人次": {"亿人次", "亿"},
    "万人次/日": {"万人次/日", "万人次"},
    "万人次": {"万人次", "万"},
    "万人": {"万人", "万"},
    "亿": {"亿人次", "亿"},
    "万": {"万人", "万"},
    "%": {"%"},
    "个百分点": {"个百分点"},
    "次": {"次", "趟"},
    "趟": {"趟", "次"},
    "册次": {"册次"},
    "次/人": {"次/人", "次", "趟"},
}

UNIT_DISPLAY = {
    "亿人次": "亿人次",
    "万人次/日": "万人次/日",
    "万人次": "万人次",
    "亿": "亿",
    "万人": "万人",
    "万": "万",
    "%": "%",
    "个百分点": "个百分点",
    "次": "次",
    "趟": "趟",
    "册次": "册次",
}


def extract_number_claims(text):
    claims = []
    for match in NUMBER_RE.finditer(text):
        raw_value = match.group(1)
        try:
            value = float(raw_value.replace(",", ""))
        except ValueError:
            continue
        unit = match.group(2)
        claims.append(
            {
                "raw": match.group(0),
                "value": value,
                "unit": unit,
                "start": match.start(),
                "end": match.end(),
            }
        )
    return claims


def _fact_value_pairs():
    pairs = []
    for fact_id, fact in corpus.FACTS.items():
        pairs.append(("fact", fact_id, fact["value"], fact["unit"], fact["display"]))
    for derived_id, item in corpus.DERIVED.items():
        pairs.append(("derived", derived_id, item["value"], item["unit"], item["display"]))
    return pairs


def match_claim(value, unit):
    best = None
    for kind, fid, expected, expected_unit, display in _fact_value_pairs():
        if expected <= 0:
            continue
        if abs(value - expected) <= max(1e-9, expected * 0.01):
            distance = abs(value - expected) / expected
            if best is None or distance < best[0]:
                best = (distance, kind, fid, expected, expected_unit, display)
    if not best:
        return None
    _, kind, fid, expected, expected_unit, display = best
    compatible = unit in UNIT_COMPAT.get(expected_unit, {expected_unit})
    return {
        "kind": kind,
        "id": fid,
        "expected": expected,
        "expected_unit": expected_unit,
        "display": display,
        "unit_ok": compatible,
    }


CLAUSE_SPLIT_RE = re.compile(r"[，,；;。\n]|(?<!\d)\.(?!\d)")

CLAUSE_OPERATOR_WORDS = ["深圳地铁", "深铁运营", "深铁集团", "地铁集团", "深铁"]
CLAUSE_CITY_WORDS = ["全市", "全深圳", "深圳全市", "整个深圳", "深圳人"]

# 出现这些词时，材料外年份是「比较基准」，不是被引数据的年份
YEAR_COMPARE_MARKERS = ["比", "较", "与", "和", "同", "对", "从", "自", "相比", "至", "到", "-", "—", "~"]


def _clause_around(text, needle):
    """取 needle 所在分句（按逗号/分号/句号切分），避免跨句误判主语。"""
    index = text.find(needle)
    if index < 0:
        return ""
    start = 0
    for match in CLAUSE_SPLIT_RE.finditer(text):
        if match.end() <= index:
            start = match.end()
        elif match.start() >= index:
            return text[start : match.start()].strip()
    return text[start:].strip()


def _clause_scope(clause):
    operator = [word for word in CLAUSE_OPERATOR_WORDS if word in clause]
    city = [word for word in CLAUSE_CITY_WORDS if word in clause]
    return operator, city


def _operator_attribution(clause):
    """分句把 28.54 归给「另一家 / 港铁」，且不是「不含港铁」这类排除说明。"""
    if any(word in clause for word in ["另一家", "其他运营", "别的运营", "其他运营商"]):
        return True
    if "港铁" in clause and not any(word in clause for word in ["不含", "不包括", "除外"]):
        return True
    return False


SAMPLE_DRAFT_MARKERS = ["30.97", "172", "另一家", "28.54"]


def is_sample_draft(text):
    return all(marker in text for marker in SAMPLE_DRAFT_MARKERS)


SAMPLE_CORRECTION = (
    "2024 年，深圳全市轨道交通客运量为 30.97 亿人次，同比增长 14.2%"
    "（深圳市统计局《深圳市2024年国民经济和社会发展统计公报》）。"
    "按 1798.95 万常住人口折算，人均乘坐次数约 172 次（计算值，"
    "不等于每个市民的实际乘坐次数）。同期，深铁运营负责的深圳市内地铁网络"
    "（不含港铁运营线路和有轨电车）全年完成客运量 28.54 亿人次"
    "（深铁集团《2024 年年度报告》§5.1）。两份材料都没有按人去重的乘客人数，"
    "因此不能回答『这一年有多少名不同乘客』。"
)


def check_draft(text):
    raw = (text or "").strip()
    norm = normalize(raw)
    annotations = []
    supported = []
    unknown_numbers = []

    def add(severity, title, quote, detail, suggestion="", evidence_ids=None):
        for item in annotations:
            if item["title"] == title and item["quote"] == quote:
                return
        annotations.append(
            {
                "severity": severity,
                "title": title,
                "quote": quote,
                "detail": detail,
                "suggestion": suggestion,
                "evidence_ids": evidence_ids or [],
            }
        )

    # 1. 数字逐项对照
    claims = extract_number_claims(norm)
    for claim in claims:
        match = match_claim(claim["value"], claim["unit"])
        if not match:
            if 1900 <= claim["value"] <= 2100 and claim["unit"] not in ("%", "个百分点"):
                continue
            unknown_numbers.append(claim["raw"])
            add(
                "warning",
                "这个数无法在已核材料中核对",
                claim["raw"],
                "该数字不在两份已核材料的原文里。若是计算值，需要写出公式；若是外部数据，需要补来源。",
                "删掉，或补上可回查的来源/计算公式。",
            )
            continue
        if not match["unit_ok"]:
            add(
                "error",
                "单位与原文不一致",
                claim["raw"],
                "已核材料中对应的数是 %s（%s），不是 %s。"
                % (match["display"], match["expected_unit"], claim["unit"]),
                "改成原文单位：%s。" % match["display"],
                [match["id"]] if match["kind"] == "fact" else [],
            )
            continue
        kind_label = "原文" if match["kind"] == "fact" else "计算值"
        supported.append(
            {
                "claim": claim["raw"],
                "note": "与已核材料一致：%s（%s）" % (match["display"], kind_label),
                "fact_id": match["id"] if match["kind"] == "fact" else None,
            }
        )

    # 2. 30.97 主语错配（只看本分句，避免把下一句的主语算进来）
    if "30.97" in norm:
        clause = _clause_around(norm, "30.97")
        operator, city = _clause_scope(clause)
        if operator and not city:
            add(
                "error",
                "主语与统计范围不符",
                "30.97 亿人次",
                "30.97 亿人次的原文主语是『深圳全市轨道交通』，不是某一家运营方。把运营方写在该数前面，会让读者以为是深铁运营的数。",
                "把该分句的主语改成『深圳全市轨道交通客运量 30.97 亿人次』，并保留出处。",
                ["A"],
            )

    # 3. 28.54 口径错配（只看本分句）
    if "28.54" in norm:
        clause = _clause_around(norm, "28.54")
        operator, city = _clause_scope(clause)
        if _operator_attribution(clause):
            add(
                "error",
                "把深铁的数当成了『另一家』",
                "28.54 亿人次",
                "28.54 亿人次是深铁运营负责的地铁网络口径，不是另一家运营商的客运量；年报明确不含港铁运营线路和有轨电车。",
                "删掉『另一家运营商』的主语，写成『深铁运营负责的线路 28.54 亿人次』。",
                ["B"],
            )
        elif city and not operator:
            add(
                "error",
                "把运营方口径当成了全市口径",
                "28.54 亿人次",
                "28.54 亿人次不含港铁运营线路和有轨电车，不能当作深圳全市总量。",
                "改用全市口径 30.97 亿人次（统计公报），或保留 28.54 并写清不含范围。",
                ["A", "B"],
            )

    # 4. 人均/每个深圳人
    if _contains_any(norm, ["每个深圳人", "每个市民", "人均", "平均每人", "平均每个"]):
        add(
            "warning",
            "『每个深圳人』需要按人去重的乘客数",
            "平均每个深圳人一年坐了约 172 趟",
            "客运量 ÷ 常住人口只能得到『按常住人口折算的人均乘坐次数』的近似值；"
            "常住人口不是实际乘客数，也没有按人去重，不能写成每个市民的真实乘坐次数。",
            "改成：『按 1798.95 万常住人口折算，人均乘坐次数约 172 次（计算值）』。",
            ["A"],
        )

    # 5. 全市出行总量
    if _contains_any(norm, ["出行总量", "全部出行", "所有出行"]):
        add(
            "warning",
            "『全市出行总量』没有材料支持",
            "是全市出行总量的权威数字",
            "统计公报给出的是『公共交通客运总量 41.66 亿人次』，只含公共交通方式；"
            "轨道交通 30.97 亿人次只是其中一种。『全市出行总量』还会包含其他方式，材料没有这个口径。",
            "改成：『深圳全市轨道交通客运量 30.97 亿人次』或『公共交通客运总量 41.66 亿人次』。",
            ["A"],
        )

    # 6. 多少人坐过
    if _contains_any(norm, ["多少人坐过", "多少名乘客", "多少人乘坐", "多少名不同", "多少借书人"]):
        add(
            "warning",
            "『多少人坐过』缺去重数据",
            "有多少人坐过地铁",
            "两份材料只有客运量（人次），没有按人去重的乘客人数；同一人坐两趟会被计两次。",
            "删掉人数结论，或明确写『材料未提供按人去重的乘客人数』。",
            ["A", "B"],
        )

    # 7. 差额归因
    if _contains_any(norm, ["差额", "相差", "之差", "2.43"]) and _contains_any(
        norm, ["另一家", "港铁", "归给", "全部由", "承担"]
    ):
        add(
            "error",
            "差额不能归给某一家",
            "两数之差 2.43 亿人次",
            "两个数统计范围不同，差额不能直接写成另一家运营商的客运量，更不能归给某一条线。",
            "保留『范围不同，不能直接相减归因』的判断，或补全市分运营方明细。",
            ["A", "B"],
        )

    # 8. 年份错配：材料外年份与语料数字出现在同一分句时报警
    explicit_years = sorted(set(int(item) for item in re.findall(r"(20\d{2})\s*年?", norm)))
    for wrong_year in explicit_years:
        if wrong_year == DATA_YEAR:
            continue
        year_index = norm.find(str(wrong_year))
        year_prefix = norm[max(0, year_index - 5) : year_index]
        if any(marker in year_prefix for marker in YEAR_COMPARE_MARKERS):
            continue  # 「比 2023 年增长 14.2%」这类同比基准年份，不当作数据年份
        touched = False
        for claim in claims:
            if str(wrong_year) in _clause_around(norm, claim["raw"]):
                touched = True
                break
        if touched:
            add(
                "error",
                "年份与材料不符",
                "%d 年" % wrong_year,
                "已核材料是 2024 年数据；把 2024 年的数字写成 %d 年，会让读者误以为这是 %d 年的数据。"
                % (wrong_year, wrong_year),
                "把年份改回 2024，或补 %d 年统计公报/年报。" % wrong_year,
                ["A", "B"],
            )
            break

    # 9. 人次当人数
    if _contains_any(norm, ["乘客人数", "人数是", "人数为", "万名乘客", "万人乘坐"]) and _contains_any(
        norm, ["客运量", "30.97", "28.54"]
    ):
        add(
            "warning",
            "人次不是人数",
            "乘客人数",
            "客运量的单位是人次，不能直接当成不同乘客人数。",
            "把『人数』改成『客运量（人次）』，或用按人去重的数据。",
            ["A", "B"],
        )

    error_quotes = [a["quote"] for a in annotations if a["severity"] == "error"]
    supported = [
        item
        for item in supported
        if not any(item["claim"] in quote or quote in item["claim"] for quote in error_quotes)
    ]
    wrong_year_tokens = [item["quote"] for item in annotations if item["title"] == "年份与材料不符"]
    supported = [
        item
        for item in supported
        if not any(token in _clause_around(norm, item["claim"]) for token in wrong_year_tokens)
    ]

    error_count = sum(1 for a in annotations if a["severity"] == "error")
    warning_count = sum(1 for a in annotations if a["severity"] == "warning")
    if error_count:
        summary = "有 %d 处必须修改，%d 处需要补限定。" % (error_count, warning_count)
    elif warning_count:
        summary = "数字都能对上，但有 %d 处表述需要补限定。" % warning_count
    else:
        summary = "数字与主语都能在已核材料中找到对应，可以进入引用。"

    result = {
        "turn": "draft",
        "draft": {
            "text": raw,
            "annotations": annotations,
            "supported": supported,
            "unknown_numbers": unknown_numbers,
            "summary": summary,
            "error_count": error_count,
            "warning_count": warning_count,
            "corrected": SAMPLE_CORRECTION if is_sample_draft(norm) else "",
            "is_sample": is_sample_draft(norm),
        },
        "mode": "rule",
        "warnings": [],
    }
    return result
