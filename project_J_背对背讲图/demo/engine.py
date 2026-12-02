"""背对背讲图 Demo 核心引擎（纯 Python 标准库）。

三条硬设计约束（对应产品交接页的「隔离验收」）：

1. 数据只在本模块：候选图只以 ``series`` 出现。抽取函数只接收讲者原话，
   不接收目标图编号、候选顺序或任何图表数据，因此向模型发请求时不可能夹带答案。
2. 关系事实（fact）是唯一中间语言：本地规则、在线模型、手动确认三种来源
   都先转成同一套固定 schema 的 fact，再交给同一套 ``evaluate_fact`` /
   ``filter_candidates``。三种模式的结果因此可复算、可逐条对照。
3. 证据必须落到周次和读数：每条 fact 的成立/不成立都返回可检查的周次与两组读数，
   页面据此高亮周次，避免只给一个「像/不像」的判断。

事实 schema（固定，抽取器不得发明字段）::

    trend            {groups: both|A|B, direction: up|down}     首末周整体升降
    weekly_trend     {groups: both|A|B, direction: up|down}     每周都比上一周升/降
    start_lead       {group: A|B}                               第 1 周谁更高
    always_lead      {group: A|B}                               全程严格高于另一组
    first_lead_week  {group: A|B, week: 1..5}                   某组第一次严格超过另一组的周次
    shape            {groups: both|A|B, shape: rise_then_fall}  先升后降
    peak_week        {group: A|B, week: 1..5}                   某组最高值所在周
    peak_order       {earlier: A|B}                             哪组更早达到最高值（严格早）
    peak_same        {}                                         两组峰值在同一周
    gap_trend        {direction: wider|narrower}                两组差距（A-B）扩大/缩小
    change_compare   {more: A|B|same, direction: up|down}       升降幅度谁更大
    flat_week        {group: A|B, week: 2..5}                   某组在第 week 周与上周持平
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DATA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "charts.json")

GROUPS = ("A", "B")
GROUP_SETS = ("both", "A", "B")
WEEKS = (1, 2, 3, 4, 5)

FACT_SPECS: Dict[str, Dict[str, Tuple[Any, ...]]] = {
    "trend": {"groups": GROUP_SETS, "direction": ("up", "down")},
    "weekly_trend": {"groups": GROUP_SETS, "direction": ("up", "down")},
    "start_lead": {"group": GROUPS},
    "always_lead": {"group": GROUPS},
    "first_lead_week": {"group": GROUPS, "week": WEEKS},
    "shape": {"groups": GROUP_SETS, "shape": ("rise_then_fall",)},
    "peak_week": {"group": GROUPS, "week": WEEKS},
    "peak_order": {"earlier": GROUPS},
    "peak_same": {},
    "gap_trend": {"direction": ("wider", "narrower")},
    "change_compare": {"more": ("A", "B", "same"), "direction": ("up", "down")},
    "flat_week": {"group": GROUPS, "week": (2, 3, 4, 5)},
}

FACT_TYPES = tuple(FACT_SPECS.keys())

# 每种题型（family）只让手动模式看到与该题型相关的关系，避免出现无关选项。
FAMILY_TYPES: Dict[str, Tuple[str, ...]] = {
    "crossing": ("trend", "weekly_trend", "start_lead", "always_lead", "first_lead_week"),
    "peak": ("trend", "weekly_trend", "shape", "peak_week", "peak_order", "peak_same"),
    "delta": ("trend", "weekly_trend", "start_lead", "change_compare", "gap_trend", "flat_week"),
}

_GROUP_LABEL = {"A": "A 组", "B": "B 组", "both": "两组"}
_DIRECTION_LABEL = {"up": "上升", "down": "下降"}

# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------

_DATA_CACHE: Optional[Dict[str, Any]] = None


def load_data(path: str = DATA_PATH) -> Dict[str, Any]:
    """读取并缓存题库 JSON。"""
    global _DATA_CACHE
    if _DATA_CACHE is None or path != DATA_PATH:
        with open(path, "r", encoding="utf-8") as fh:
            _DATA_CACHE = json.load(fh)
    return _DATA_CACHE


def list_sets() -> List[Dict[str, Any]]:
    """返回可玩的套题列表（不含任何答案标签）。"""
    return [
        {"id": s["id"], "index": s["index"], "family": s["family"]}
        for s in load_data()["sets"]
    ]


def get_set(set_id: str) -> Optional[Dict[str, Any]]:
    for s in load_data()["sets"]:
        if s["id"] == set_id:
            return s
    return None


def set_public_meta(set_obj: Dict[str, Any]) -> Dict[str, Any]:
    """只含展示所需、且不泄露目标信息的元数据。"""
    data = load_data()
    return {
        "set_id": set_obj["id"],
        "set_index": set_obj["index"],
        "title": data["title"],
        "unit": data["unit"],
        "weeks": list(data["weeks"]),
        "y_max": data["y_max"],
        "family": set_obj["family"],
    }


def chart_by_key(set_obj: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    for chart in set_obj["charts"]:
        if chart["key"] == key:
            return chart
    return None


# ---------------------------------------------------------------------------
# fact 构造 / 校验 / 描述
# ---------------------------------------------------------------------------


def fact_key(fact: Dict[str, Any]) -> str:
    return json.dumps([fact["type"], fact.get("params", {})], ensure_ascii=False, sort_keys=True)


def normalize_fact(type_: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """校验并归一化一条 fact；不合法时返回 None。"""
    spec = FACT_SPECS.get(type_)
    if spec is None:
        return None
    params = params or {}
    if set(params.keys()) != set(spec.keys()):
        return None
    clean: Dict[str, Any] = {}
    for name, allowed in spec.items():
        value = params.get(name)
        if name in ("week",):
            try:
                value = int(value)
            except (TypeError, ValueError):
                return None
        if value not in allowed:
            return None
        clean[name] = value
    return {"type": type_, "params": clean}


def make_fact(type_: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    return normalize_fact(type_, params)


def _groups_of(fact: Dict[str, Any]) -> List[str]:
    groups = fact["params"]["groups"]
    return ["A", "B"] if groups == "both" else [groups]


def describe_fact(fact: Dict[str, Any]) -> str:
    """把 fact 说成一句人话（用于「我听到的是」与追问选项）。"""
    t = fact["type"]
    p = fact["params"]
    if t == "trend":
        return f"{_GROUP_LABEL[p['groups']]}整体在{_DIRECTION_LABEL[p['direction']]}"
    if t == "weekly_trend":
        return f"{_GROUP_LABEL[p['groups']]}每周都比上一周{'高' if p['direction'] == 'up' else '低'}"
    if t == "start_lead":
        other = "B" if p["group"] == "A" else "A"
        return f"第 1 周 {p['group']} 组高于 {other} 组"
    if t == "always_lead":
        other = "B" if p["group"] == "A" else "A"
        return f"{p['group']} 组全程都严格高于 {other} 组"
    if t == "first_lead_week":
        other = "B" if p["group"] == "A" else "A"
        if p["week"] == 1:
            return f"{p['group']} 组第 1 周就首次超过 {other} 组"
        return f"{p['group']} 组到第 {p['week']} 周才首次超过 {other} 组"
    if t == "shape":
        return f"{_GROUP_LABEL[p['groups']]}都先升后降"
    if t == "peak_week":
        return f"{p['group']} 组的最高值出现在第 {p['week']} 周"
    if t == "peak_order":
        other = "B" if p["earlier"] == "A" else "A"
        return f"{p['earlier']} 组比 {other} 组更早达到最高值"
    if t == "peak_same":
        return "两组的最高值出现在同一周"
    if t == "gap_trend":
        return "两组差距在扩大" if p["direction"] == "wider" else "两组差距在缩小"
    if t == "change_compare":
        word = _DIRECTION_LABEL[p["direction"]] + "幅度"
        if p["more"] == "same":
            return f"两组{word}相同"
        other = "B" if p["more"] == "A" else "A"
        return f"{p['more']} 组的{word}比 {other} 组大"
    if t == "flat_week":
        return f"{p['group']} 组从第 {p['week'] - 1} 周到第 {p['week']} 周没有变化"
    return t


def canonical_sentence(fact: Dict[str, Any]) -> str:
    """给追问选项用的完整句子（会被当作补充讲稿重新解析）。"""
    return describe_fact(fact) + "。"


# ---------------------------------------------------------------------------
# 关系求值：一条 fact 在一张图的数列上是否成立，并给出周次与读数证据
# ---------------------------------------------------------------------------


def _fmt_series(values: Sequence[int]) -> str:
    return " → ".join(str(v) for v in values)


def _result(holds: bool, weeks: Sequence[int], readings: str, why: str) -> Dict[str, Any]:
    return {
        "holds": bool(holds),
        "evidence": [{"weeks": list(weeks), "readings": readings, "why": why}],
        "fail_why": None if holds else why,
    }


def _week_values(series: Dict[str, Sequence[int]], week: int) -> Tuple[int, int]:
    return int(series["A"][week - 1]), int(series["B"][week - 1])


def _peak_info(values: Sequence[int]) -> Dict[str, Any]:
    values = [int(v) for v in values]
    best = max(values)
    weeks = [i + 1 for i, v in enumerate(values) if v == best]
    if len(weeks) == 1:
        return {"week": weeks[0], "value": best, "tied": False, "tied_weeks": weeks}
    return {"week": None, "value": best, "tied": True, "tied_weeks": weeks}


def _first_lead_week(series: Dict[str, Sequence[int]], group: str) -> Optional[int]:
    other = "B" if group == "A" else "A"
    for i in range(5):
        if int(series[group][i]) > int(series[other][i]):
            return i + 1
    return None


def _strict_rise_then_fall(values: Sequence[int]) -> Optional[int]:
    values = [int(v) for v in values]
    for peak_index in range(1, 4):
        rising = all(values[i + 1] > values[i] for i in range(peak_index))
        falling = all(values[i + 1] < values[i] for i in range(peak_index, 4))
        if rising and falling:
            return peak_index + 1
    return None


def evaluate_fact(fact: Dict[str, Any], series: Dict[str, Sequence[int]]) -> Dict[str, Any]:
    """判断一条 fact 是否被某张图（series）支持。

    返回 ``{"holds": bool, "evidence": [{"weeks", "readings", "why"}], "fail_why"}``。
    """
    t = fact["type"]
    p = fact["params"]
    s = {k: [int(x) for x in v] for k, v in series.items()}

    if t == "trend":
        groups = _groups_of(fact)
        want = p["direction"]
        readings = "；".join(f"{g} 组：{_fmt_series(s[g])}" for g in groups)
        ok = all((s[g][-1] - s[g][0] > 0) if want == "up" else (s[g][-1] - s[g][0] < 0) for g in groups)
        if ok:
            why = f"首末周比较：{'；'.join(f'{g} 组 {s[g][0]} → {s[g][-1]}' for g in groups)}"
        else:
            bad = []
            for g in groups:
                v0, v5 = s[g][0], s[g][-1]
                if (want == "up" and v5 <= v0) or (want == "down" and v5 >= v0):
                    bad.append(f"{g} 组第 1 周为 {v0}、第 5 周为 {v5}，并未整体{_DIRECTION_LABEL[want]}")
            why = "；".join(bad)
        return _result(ok, (1, 5), readings, why)

    if t == "weekly_trend":
        groups = _groups_of(fact)
        want = p["direction"]
        readings_parts = []
        bad = []
        for g in groups:
            diffs = [s[g][i + 1] - s[g][i] for i in range(4)]
            sign = "升" if want == "up" else "降"
            readings_parts.append(
                f"{g} 组每周变化：" + "、".join(
                    f"第 {i + 1}→{i + 2} 周 {d:+d}" for i, d in enumerate(diffs)
                )
            )
            for i, d in enumerate(diffs):
                if (want == "up" and d <= 0) or (want == "down" and d >= 0):
                    bad.append(
                        f"{g} 组第 {i + 1} 周到第 {i + 2} 周从 {s[g][i]} 变为 {s[g][i + 1]}，不是每周都{sign}"
                    )
        readings = "；".join(readings_parts)
        return _result(not bad, (1, 2, 3, 4, 5), readings, "；".join(bad) if bad else f"相邻周逐项比较：每周都{sign}")

    if t == "start_lead":
        g = p["group"]
        o = "B" if g == "A" else "A"
        a, b = s[g][0], s[o][0]
        ok = a > b
        readings = f"第 1 周 {g} 组 {a}、{o} 组 {b}"
        why = f"第 1 周 {g} 组 {a} {'>' if ok else '≤'} {o} 组 {b}"
        return _result(ok, (1,), readings, why)

    if t == "always_lead":
        g = p["group"]
        o = "B" if g == "A" else "A"
        bad_weeks = [i + 1 for i in range(5) if not (s[g][i] > s[o][i])]
        ok = not bad_weeks
        readings = "；".join(
            f"第 {i + 1} 周 {g}={s[g][i]}、{o}={s[o][i]}" for i in range(5)
        )
        if ok:
            why = f"五周逐周比较：{g} 组都严格高于 {o} 组"
        else:
            w = bad_weeks[0]
            why = f"第 {w} 周 {g}={s[g][w - 1]}、{o}={s[o][w - 1]}，{g} 组并未全程领先"
        return _result(ok, tuple(bad_weeks) or (1, 2, 3, 4, 5), readings, why)

    if t == "first_lead_week":
        g = p["group"]
        o = "B" if g == "A" else "A"
        actual = _first_lead_week(s, g)
        want = p["week"]
        readings = "；".join(f"第 {i + 1} 周 {g}={s[g][i]}、{o}={s[o][i]}" for i in range(5))
        if actual == want:
            why = f"第 1–{want - 1} 周 {g} 均未超过 {o}；第 {want} 周 {g}={s[g][want - 1]} > {o}={s[o][want - 1]}".replace(
                "第 1–1 周", "第 1 周前"
            )
            return _result(True, (want,), readings, why)
        if actual is None:
            why = f"{g} 组五周都没有严格超过 {o} 组"
            return _result(False, (1, 2, 3, 4, 5), readings, why)
        why = (
            f"{g} 组第一次超过 {o} 组其实在第 {actual} 周"
            f"（第 {want} 周时 {g}={s[g][want - 1]}、{o}={s[o][want - 1]}）"
        )
        return _result(False, (actual, want), readings, why)

    if t == "shape":
        groups = _groups_of(fact)
        parts = []
        bad = []
        for g in groups:
            peak = _strict_rise_then_fall(s[g])
            if peak is None:
                bad.append(f"{g} 组并非先严格上升后严格下降（{_fmt_series(s[g])}）")
            else:
                parts.append(f"{g} 组第 {peak} 周达到峰值 {s[g][peak - 1]}")
        return _result(not bad, (1, 2, 3, 4, 5), "；".join(parts) or "；".join(bad), "；".join(bad) if bad else "；".join(parts))

    if t == "peak_week":
        g = p["group"]
        info = _peak_info(s[g])
        want = p["week"]
        readings = f"{g} 组：{_fmt_series(s[g])}"
        if info["tied"]:
            why = f"{g} 组最高值 {info['value']} 并列出现在第 {'、'.join(str(w) for w in info['tied_weeks'])} 周，不能唯一到某一周"
            return _result(False, tuple(info["tied_weeks"]), readings, why)
        ok = info["week"] == want
        why = (
            f"{g} 组最高值 {info['value']} 出现在第 {info['week']} 周"
            if ok
            else f"{g} 组最高值 {info['value']} 实际出现在第 {info['week']} 周，不是第 {want} 周"
        )
        return _result(ok, (want, info["week"]), readings, why)

    if t == "peak_order":
        pa = _peak_info(s["A"])
        pb = _peak_info(s["B"])
        readings = (
            f"A 组峰值 {pa['value']}（第 {pa['week']} 周）；"
            f"B 组峰值 {pb['value']}（第 {pb['week']} 周）"
            if not (pa["tied"] or pb["tied"])
            else f"A 组：{_fmt_series(s['A'])}；B 组：{_fmt_series(s['B'])}"
        )
        if pa["tied"] or pb["tied"]:
            why = "至少一组存在并列的最高值，无法判断谁更早达峰"
            return _result(False, (), readings, why)
        if pa["week"] == pb["week"]:
            why = f"两组都在第 {pa['week']} 周达峰，没有谁更早（要求严格早于另一组）"
            return _result(False, (pa["week"], pb["week"]), readings, why)
        earlier_group = "A" if pa["week"] < pb["week"] else "B"
        ok = p["earlier"] == earlier_group
        why = (
            f"A 组第 {pa['week']} 周达峰、B 组第 {pb['week']} 周达峰，"
            f"{earlier_group} 组更早"
        )
        return _result(ok, (pa["week"], pb["week"]), readings, why)

    if t == "peak_same":
        pa = _peak_info(s["A"])
        pb = _peak_info(s["B"])
        readings = (
            f"A 组峰值 {pa['value']}（第 {pa['week']} 周）；"
            f"B 组峰值 {pb['value']}（第 {pb['week']} 周）"
            if not (pa["tied"] or pb["tied"])
            else f"A 组：{_fmt_series(s['A'])}；B 组：{_fmt_series(s['B'])}"
        )
        ok = (not pa["tied"]) and (not pb["tied"]) and pa["week"] == pb["week"]
        why = "两组峰值在同一周" if ok else "两组峰值不在同一周（或存在并列最高值）"
        return _result(ok, (pa["week"], pb["week"]), readings, why)

    if t == "gap_trend":
        gap = [s["A"][i] - s["B"][i] for i in range(5)]
        delta = gap[-1] - gap[0]
        want = p["direction"]
        ok = (delta > 0) if want == "wider" else (delta < 0)
        readings = f"A−B 差距：{_fmt_series(gap)}"
        if delta == 0:
            why = f"第 1 周到第 5 周的差距都是 {gap[0]}，没有扩大或缩小"
        else:
            why = f"差距第 1 周为 {gap[0]}、第 5 周为 {gap[-1]}，在{'扩大' if delta > 0 else '缩小'}"
        return _result(ok, (1, 5), readings, why)

    if t == "change_compare":
        direction = p["direction"]
        sign = "降" if direction == "down" else "升"
        magnitude: Dict[str, int] = {}
        bad = []
        for g in GROUPS:
            delta = s[g][0] - s[g][-1] if direction == "down" else s[g][-1] - s[g][0]
            if delta <= 0:
                bad.append(f"{g} 组并未{direction == 'down' and '下降' or '上升'}（{s[g][0]} → {s[g][-1]}）")
            magnitude[g] = delta
        readings = (
            f"A 组 {s['A'][0]} → {s['A'][-1]}（{sign} {abs(s['A'][0] - s['A'][-1])}）；"
            f"B 组 {s['B'][0]} → {s['B'][-1]}（{sign} {abs(s['B'][0] - s['B'][-1])}）"
        )
        if bad:
            return _result(False, (1, 5), readings, "；".join(bad))
        want = p["more"]
        if want == "same":
            ok = magnitude["A"] == magnitude["B"]
        else:
            other = "B" if want == "A" else "A"
            ok = magnitude[want] > magnitude[other]
        if ok:
            why = f"A 组{sign} {magnitude['A']}、B 组{sign} {magnitude['B']}" + ("，相同" if want == "same" else "")
        else:
            if want == "same":
                why = f"A 组{sign} {magnitude['A']}、B 组{sign} {magnitude['B']}，并不相同"
            else:
                other = "B" if want == "A" else "A"
                why = f"{want} 组{sign} {magnitude[want]}，并不比 {other} 组（{sign} {magnitude[other]}）多"
        return _result(ok, (1, 5), readings, why)

    if t == "flat_week":
        g = p["group"]
        w = p["week"]
        a, b = s[g][w - 2], s[g][w - 1]
        ok = a == b
        readings = f"{g} 组第 {w - 1} 周 {a}、第 {w} 周 {b}"
        why = (
            f"{g} 组第 {w - 1} 周到第 {w} 周保持 {a}"
            if ok
            else f"{g} 组第 {w - 1} 周到第 {w} 周从 {a} 变为 {b}，发生了变化"
        )
        return _result(ok, (w - 1, w), readings, why)

    raise ValueError(f"未知关系类型: {t}")


# ---------------------------------------------------------------------------
# 候选筛选 / 追问 / 零匹配解释
# ---------------------------------------------------------------------------


def filter_candidates(
    facts: Sequence[Dict[str, Any]], set_obj: Dict[str, Any]
) -> Dict[str, Any]:
    """用一组 fact 筛候选图。返回每张图的逐条核对结果与剩余候选 key。"""
    candidates = []
    for chart in set_obj["charts"]:
        checks = []
        holds_all = bool(facts)
        for fact in facts:
            evaluation = evaluate_fact(fact, chart["series"])
            checks.append(
                {
                    "fact": fact,
                    "text": describe_fact(fact),
                    "holds": evaluation["holds"],
                    "evidence": evaluation["evidence"],
                    "fail_why": evaluation["fail_why"],
                }
            )
            if not evaluation["holds"]:
                holds_all = False
        candidates.append(
            {
                "key": chart["key"],
                "holds": bool(facts) and holds_all,
                "checks": checks,
            }
        )
    remaining = [c["key"] for c in candidates if c["holds"]]
    return {"candidates": candidates, "remaining_keys": remaining}


def _ask_result(fact: Dict[str, Any], question: str, options: List[Dict[str, Any]], basis: str) -> Dict[str, Any]:
    return {
        "fact": fact,
        "question": question,
        "options": options,
        "basis": basis,
    }


def _option_for(fact: Dict[str, Any], label: Optional[str] = None) -> Dict[str, Any]:
    return {"label": label or describe_fact(fact), "sentence": canonical_sentence(fact)}


def _ask_first_lead(series_list: Sequence[Dict[str, Sequence[int]]], group: str) -> Optional[Dict[str, Any]]:
    values = [_first_lead_week(s, group) for s in series_list]
    distinct = sorted({v for v in values if v is not None})
    if len(distinct) < 2 or any(v is None for v in values):
        return None
    fact = make_fact("first_lead_week", {"group": group, "week": distinct[0]})
    options = [
        _option_for(make_fact("first_lead_week", {"group": group, "week": v}), f"第 {v} 周")
        for v in distinct
    ]
    other = "B" if group == "A" else "A"
    return _ask_result(
        fact,
        f"搭档还分不清：{group} 组第一次超过 {other} 组是在第几周？",
        options,
        "剩下的候选图在「首次反超周次」上不同。",
    )


def _ask_start_lead(series_list: Sequence[Dict[str, Sequence[int]]]) -> Optional[Dict[str, Any]]:
    holds = [evaluate_fact(make_fact("start_lead", {"group": "A"}), s)["holds"] for s in series_list]
    if all(holds) or not any(holds):
        return None
    fact = make_fact("start_lead", {"group": "A"})
    return _ask_result(
        fact,
        "搭档还分不清：第 1 周哪一组更高？",
        [_option_for(make_fact("start_lead", {"group": g})) for g in GROUPS],
        "剩下的候选图在第 1 周的领先关系上不同。",
    )


def _ask_always_lead(series_list: Sequence[Dict[str, Sequence[int]]]) -> Optional[Dict[str, Any]]:
    hold_a = [evaluate_fact(make_fact("always_lead", {"group": "A"}), s)["holds"] for s in series_list]
    hold_b = [evaluate_fact(make_fact("always_lead", {"group": "B"}), s)["holds"] for s in series_list]
    if hold_a == hold_b:
        return None
    return _ask_result(
        make_fact("always_lead", {"group": "A"}),
        "搭档还分不清：哪一组从第 1 周起一直领先？",
        [_option_for(make_fact("always_lead", {"group": g})) for g in GROUPS],
        "剩下的候选图在「是否全程领先」上不同。",
    )


def _ask_peak_order(series_list: Sequence[Dict[str, Sequence[int]]]) -> Optional[Dict[str, Any]]:
    hold_a = [evaluate_fact(make_fact("peak_order", {"earlier": "A"}), s)["holds"] for s in series_list]
    hold_b = [evaluate_fact(make_fact("peak_order", {"earlier": "B"}), s)["holds"] for s in series_list]
    if hold_a == hold_b:
        return None
    return _ask_result(
        make_fact("peak_order", {"earlier": "A"}),
        "搭档还分不清：哪一组更早达到最高值？",
        [_option_for(make_fact("peak_order", {"earlier": g})) for g in GROUPS],
        "剩下的候选图在「峰值先后」上不同。",
    )


def _ask_peak_week(series_list: Sequence[Dict[str, Sequence[int]]], group: str) -> Optional[Dict[str, Any]]:
    weeks = []
    for s in series_list:
        info = _peak_info(s[group])
        if info["week"] is None:
            return None
        weeks.append(info["week"])
    distinct = sorted(set(weeks))
    if len(distinct) < 2:
        return None
    fact = make_fact("peak_week", {"group": group, "week": distinct[0]})
    return _ask_result(
        fact,
        f"搭档还分不清：{group} 组的最高值出现在第几周？",
        [
            _option_for(make_fact("peak_week", {"group": group, "week": w}), f"第 {w} 周")
            for w in distinct
        ],
        "剩下的候选图在「峰值周次」上不同。",
    )


def _ask_gap(series_list: Sequence[Dict[str, Sequence[int]]]) -> Optional[Dict[str, Any]]:
    holds = {
        direction: [evaluate_fact(make_fact("gap_trend", {"direction": direction}), s)["holds"] for s in series_list]
        for direction in ("wider", "narrower")
    }
    if holds["wider"] == holds["narrower"]:
        return None
    return _ask_result(
        make_fact("gap_trend", {"direction": "wider"}),
        "搭档还分不清：两组的差距是在扩大还是缩小？",
        [
            _option_for(make_fact("gap_trend", {"direction": direction}))
            for direction in ("wider", "narrower")
        ],
        "剩下的候选图在「差距走向」上不同。",
    )


def _ask_change_compare(series_list: Sequence[Dict[str, Sequence[int]]]) -> Optional[Dict[str, Any]]:
    candidates = [
        make_fact("change_compare", {"more": more, "direction": "down"})
        for more in ("A", "B", "same")
    ]
    per_chart = []
    for s in series_list:
        held = [f for f in candidates if evaluate_fact(f, s)["holds"]]
        if len(held) != 1:
            return None
        per_chart.append(held[0])
    if len({fact_key(f) for f in per_chart}) < 2:
        return None
    return _ask_result(
        per_chart[0],
        "搭档还分不清：哪一组的下降幅度更大？",
        [_option_for(f) for f in per_chart],
        "剩下的候选图在「下降幅度」上不同。",
    )


def _ask_flat_week(series_list: Sequence[Dict[str, Sequence[int]]]) -> Optional[Dict[str, Any]]:
    for group in GROUPS:
        for week in (2, 3, 4, 5):
            fact = make_fact("flat_week", {"group": group, "week": week})
            holds = [evaluate_fact(fact, s)["holds"] for s in series_list]
            if all(holds) or not any(holds):
                continue
            return _ask_result(
                fact,
                f"搭档还分不清：{group} 组从第 {week - 1} 周到第 {week} 周有没有变化？",
                [_option_for(fact), _option_for(make_fact("flat_week", {"group": group, "week": week}), "有变化")],
                "剩下的候选图在「某一周是否持平」上不同。",
            )
    return None


def _discriminate(set_obj: Dict[str, Any], remaining_keys: Sequence[str]) -> Optional[Dict[str, Any]]:
    """找出能区分剩余候选的最小关系断言，并生成追问。

    追问只在「部分候选成立、部分不成立」的关系上产生；选项是可直接补进
    讲稿的标准句，讲者回答后重新解析即可收敛。
    """
    if len(remaining_keys) < 2:
        return None
    charts = [chart_by_key(set_obj, k) for k in remaining_keys]
    charts = [c for c in charts if c]
    if len(charts) < 2:
        return None
    series_list = [c["series"] for c in charts]
    family = set_obj["family"]

    if family == "crossing":
        for group in GROUPS:
            ask = _ask_first_lead(series_list, group)
            if ask:
                return ask
        return _ask_start_lead(series_list) or _ask_always_lead(series_list)
    if family == "peak":
        return (
            _ask_peak_order(series_list)
            or _ask_peak_week(series_list, "A")
            or _ask_peak_week(series_list, "B")
        )
    if family == "delta":
        return (
            _ask_change_compare(series_list)
            or _ask_gap(series_list)
            or _ask_start_lead(series_list)
        )
    return None


def build_ask(
    set_obj: Dict[str, Any], remaining_keys: Sequence[str], followup_left: int
) -> Optional[Dict[str, Any]]:
    """仅当还剩两张（或多张）候选且还能追问时，生成一个追问。"""
    if followup_left <= 0 or len(remaining_keys) < 2:
        return None
    ask = _discriminate(set_obj, remaining_keys)
    if ask:
        ask["followup_left"] = followup_left
        return ask
    return None


def build_zero_reason(
    facts: Sequence[Dict[str, Any]], filter_result: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """所有候选都被排除时，给出每条关系在每张图上的反证。"""
    if filter_result["remaining_keys"]:
        return None
    conflicted = []
    for idx, fact in enumerate(facts):
        per_candidate = []
        any_holds = False
        for cand in filter_result["candidates"]:
            check = cand["checks"][idx]
            if check["holds"]:
                any_holds = True
            per_candidate.append(
                {
                    "key": cand["key"],
                    "fail_why": check["fail_why"],
                    "weeks": check["evidence"][0]["weeks"] if check["evidence"] else [],
                }
            )
        if any_holds:
            continue
        conflicted.append(
            {
                "text": describe_fact(fact),
                "quote": fact.get("quote", ""),
                "per_candidate": per_candidate,
            }
        )
    if not conflicted:
        return None
    return {
        "summary": "你这句话在两张候选图里都不成立，搭档没有图可以留下。",
        "facts": conflicted,
        "hint": "核对组别或周次后改一稿；也可以请讲者用「手动选关系」确认自己真正想说的关系。",
    }


# ---------------------------------------------------------------------------
# 手动模式：让讲者从固定关系表里确认自己表达的关系
# ---------------------------------------------------------------------------


def _manual_option(fact: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": fact_key(fact), "label": describe_fact(fact), "fact": fact}


def manual_catalog(set_obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    """按题型给出可勾选的关系表（只含该题型相关关系，不含任何答案）。"""
    family = set_obj["family"]
    groups: List[Dict[str, Any]] = []

    def add(title: str, facts: Iterable[Optional[Dict[str, Any]]]) -> None:
        options = [_manual_option(f) for f in facts if f]
        if options:
            groups.append({"title": title, "options": options})

    trend_facts = [
        make_fact("trend", {"groups": g, "direction": d})
        for g in GROUP_SETS
        for d in ("up", "down")
    ]
    weekly_facts = [
        make_fact("weekly_trend", {"groups": g, "direction": d})
        for g in GROUP_SETS
        for d in ("up", "down")
    ]

    if family == "crossing":
        add("整体与每周趋势", trend_facts + weekly_facts)
        add(
            "领先与反超",
            [
                make_fact("start_lead", {"group": g}) for g in GROUPS
            ]
            + [make_fact("always_lead", {"group": g}) for g in GROUPS]
            + [
                make_fact("first_lead_week", {"group": g, "week": w})
                for g in GROUPS
                for w in WEEKS
            ],
        )
    elif family == "peak":
        add("整体趋势", trend_facts[:6])
        add("先升后降", [make_fact("shape", {"groups": g, "shape": "rise_then_fall"}) for g in GROUP_SETS])
        add(
            "峰值",
            [make_fact("peak_order", {"earlier": g}) for g in GROUPS]
            + [make_fact("peak_same")]
            + [
                make_fact("peak_week", {"group": g, "week": w})
                for g in GROUPS
                for w in WEEKS
            ],
        )
    elif family == "delta":
        add("整体趋势", trend_facts)
        add(
            "升降幅度",
            [
                make_fact("change_compare", {"more": m, "direction": "down"})
                for m in ("A", "B", "same")
            ],
        )
        add(
            "差距",
            [
                make_fact("gap_trend", {"direction": d})
                for d in ("wider", "narrower")
            ],
        )
        add(
            "周次变化",
            [
                make_fact("flat_week", {"group": g, "week": w})
                for g in GROUPS
                for w in (2, 3, 4, 5)
            ],
        )
    return groups


def quick_manual_catalog(set_obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    """手动模式的快捷断言：每套题给 4 条常用关系，减少下拉查找。"""
    family = set_obj["family"]
    if family == "crossing":
        facts = [
            make_fact("trend", {"groups": "both", "direction": "up"}),
            make_fact("first_lead_week", {"group": "A", "week": 3}),
            make_fact("first_lead_week", {"group": "A", "week": 4}),
            make_fact("always_lead", {"group": "A"}),
        ]
    elif family == "peak":
        facts = [
            make_fact("shape", {"groups": "both", "shape": "rise_then_fall"}),
            make_fact("peak_order", {"earlier": "A"}),
            make_fact("peak_order", {"earlier": "B"}),
            make_fact("peak_same"),
        ]
    else:
        facts = [
            make_fact("trend", {"groups": "both", "direction": "down"}),
            make_fact("change_compare", {"more": "A", "direction": "down"}),
            make_fact("change_compare", {"more": "B", "direction": "down"}),
            make_fact("gap_trend", {"direction": "wider"}),
        ]
    return [_manual_option(f) for f in facts if f]


# ---------------------------------------------------------------------------
# 本地规则抽取（离线兜底）：把一句中文讲稿转成 fact 列表
# ---------------------------------------------------------------------------

_CN_DIGIT = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
_NUM = r"[一二三四五六七八九十两\d]+"
_WEEK_RE = re.compile(rf"第\s*({_NUM})\s*(?:个)?\s*(?:周|星期)")


def _to_int(token: str) -> Optional[int]:
    token = token.strip()
    if token.isdigit():
        return int(token)
    if token == "十":
        return 10
    if token.startswith("十"):
        rest = _CN_DIGIT.get(token[1:], 0)
        return 10 + rest if rest else None
    if token in _CN_DIGIT:
        return _CN_DIGIT[token]
    return None


def _norm_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("Ａ", "A").replace("Ｂ", "B")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _split_clauses(text: str) -> List[str]:
    parts = re.split(r"[。；;！？!?，,\n]+", text)
    return [p.strip(" ：:、") for p in parts if p and p.strip(" ：:、")]


def _mentioned_groups(text: str) -> Tuple[bool, bool]:
    return (bool(re.search(r"A\s*(?:组)?", text, re.I)), bool(re.search(r"B\s*(?:组)?", text, re.I)))


def _group_from_mentions(text: str, default: str = "both") -> Optional[str]:
    has_a, has_b = _mentioned_groups(text)
    both_marker = bool(re.search(r"两(?:组|班|边|条)|都|均|A\s*[、,和与]\s*B|AB", text, re.I))
    if both_marker or (has_a and has_b):
        return "both"
    if has_a and not has_b:
        return "A"
    if has_b and not has_a:
        return "B"
    return default


def _week_at(text: str, match: re.Match) -> Optional[int]:
    if "w" in match.groupdict() and match.group("w"):
        return _to_int(match.group("w"))
    return None


def _find_first_week(text: str) -> Optional[int]:
    m = _WEEK_RE.search(text)
    if not m:
        return None
    return _to_int(m.group(1))


def _infer_direction(text: str) -> Optional[str]:
    if re.search(r"下降|减少|降低|变少|下滑|走低|往下走|往下|跌|掉|回落|降幅|跌幅", text):
        return "down"
    if re.search(r"上升|升高|增加|增长|变多|上涨|走高|往上走|往上|涨|升幅|涨幅", text):
        return "up"
    return None


def _rule_shape(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"先\s*(?:升|涨|增|上升|上涨|增长|走高)", text):
        return None
    if not re.search(r"后\s*(?:降|跌|回落|下降|减少|下滑|走低)", text):
        return None
    groups = _group_from_mentions(text, "both")
    return make_fact("shape", {"groups": groups, "shape": "rise_then_fall"})


def _rule_peak_same(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"最高|峰值|顶点|顶峰|达峰|到顶|最高值", text):
        return None
    if re.search(r"同一周|同时|一起|相同|一样|同一个?周", text):
        return make_fact("peak_same", {})
    # 「两组都在第 3 周达到最高」= 同一周达峰
    if re.search(r"两组|都|均", text) and _find_first_week(text) in WEEKS:
        return make_fact("peak_same", {})
    return None


def _rule_peak_order(text: str) -> Optional[Dict[str, Any]]:
    peak = re.search(r"达峰|到顶|最高值|峰值|顶峰|顶点", text)
    if not peak:
        return None
    # 形如「B 比 A 晚/早」或「B 的峰值比 A 晚了」
    m = re.search(
        r"(?P<g1>[AB])\s*(?:组)?[^。]{0,8}?比\s*(?P<g2>[AB])\s*(?:组)?[^。]{0,10}?(?P<order>晚|早)",
        text,
        re.I,
    )
    if m:
        g1, g2, word = m.group("g1").upper(), m.group("g2").upper(), m.group("order")
        earlier = g2 if word == "晚" else g1
        return make_fact("peak_order", {"earlier": earlier})
    # 形如「B 在 A 之后/之前达峰」
    m3 = re.search(
        r"(?P<g1>[AB])\s*(?:组)?[^。]{0,8}?(?:在|比)\s*(?P<g2>[AB])\s*(?:组)?"
        r"[^。]{0,8}?(?P<rel>之后|以后|之前|以前)",
        text,
        re.I,
    )
    if m3:
        g1, g2 = m3.group("g1").upper(), m3.group("g2").upper()
        earlier = g2 if m3.group("rel") in ("之后", "以后") else g1
        return make_fact("peak_order", {"earlier": earlier})
    # 形如「B 晚一周到顶」「B 早达峰」：只提一组时，另一组视为 A
    m2 = re.search(r"(?P<g>[AB])\s*(?:组)?[^。]{0,6}?(?P<order>晚|早)[^。]{0,6}?(?:达峰|到顶|最高|峰值)", text, re.I)
    if m2:
        g = m2.group("g").upper()
        word = m2.group("order")
        earlier = ("B" if g == "A" else "A") if word == "晚" else g
        return make_fact("peak_order", {"earlier": earlier})
    return None


def _rule_peak_week(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"最高|峰值|顶点|顶峰|达峰|到顶|最高值", text):
        return None
    week = _find_first_week(text)
    if not week or week not in WEEKS:
        return None
    if re.search(r"同一周|同时", text):
        return None
    groups = _group_from_mentions(text, "both")
    if groups == "both":
        # 「两组都在第 3 周达峰」这类话在本题型里不唯一，交给追问
        return None
    return make_fact("peak_week", {"group": groups, "week": week})


def _rule_first_lead(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"超过|反超|领先|追上|赶超|翻过来|翻盘|压过|超越", text):
        return None
    # 排除「一直领先」这类全程描述（交给 always_lead）
    if re.search(r"一直|始终|全程|自始至终", text):
        return None
    g_match = re.search(r"(?P<g>[AB])\s*组?", text, re.I)
    week = _find_first_week(text)
    if not g_match:
        return None
    group = g_match.group("g").upper()
    # 排除比较句「A 比 B 高」类：没有周次、没有首次/第一次/就/才等时间词
    has_first_hint = bool(re.search(r"首次|第一次|才|就|开始|从", text))
    if week is None and not has_first_hint:
        return None
    if week is None:
        return None
    if week not in WEEKS:
        return None
    return make_fact("first_lead_week", {"group": group, "week": week})


def _rule_from_week_lead(text: str) -> Optional[Dict[str, Any]]:
    """「A 从第 3 周起就一直领先」这类：第 1 周起=全程，之后=第一次领先周次。"""
    m = re.search(r"从\s*第\s*(?P<w>[一二三四五六七八九十两\d]+)\s*周\s*(?:开始|起|以来)", text)
    if not m:
        return None
    if not re.search(r"一直|始终|都|就", text):
        return None
    if not re.search(r"领先|更高|高于|超过|在上|居上", text):
        return None
    g = re.search(r"(?P<g>[AB])\s*组?", text, re.I)
    if not g:
        return None
    week = _to_int(m.group("w"))
    if week not in WEEKS:
        return None
    group = g.group("g").upper()
    if week == 1:
        return make_fact("always_lead", {"group": group})
    return make_fact("first_lead_week", {"group": group, "week": week})


def _rule_always_lead(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"一直|始终|全程|从头到尾|自始至终|从第\s*[1一]\s*周起", text):
        return None
    if not re.search(
        r"领先|更高|高于|超过|在上|居上|比\s*(?:另一组|[AB]\s*组?)\s*高", text, re.I
    ):
        return None
    m = re.search(r"(?P<g>[AB])\s*组?", text, re.I)
    if not m:
        return None
    return make_fact("always_lead", {"group": m.group("g").upper()})


def _rule_start_lead(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"第\s*[1一]\s*周|一开始|起点|开头|首周|第一周", text):
        return None
    if not re.search(r"更高|领先|高于|超过|在上", text):
        return None
    m = re.search(r"(?P<g>[AB])\s*组?", text, re.I)
    if not m:
        return None
    return make_fact("start_lead", {"group": m.group("g").upper()})


def _rule_gap(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"差距|相差|距离|差值", text):
        return None
    if re.search(r"扩大|拉大|变大|变宽|增加|拉开|越来越大|越拉越大|越来越宽", text):
        return make_fact("gap_trend", {"direction": "wider"})
    if re.search(r"缩小|收窄|变小|接近|减少|拉近|越来越小|越来越近|越来越窄", text):
        return make_fact("gap_trend", {"direction": "narrower"})
    return None


def _rule_change_compare(text: str) -> Optional[Dict[str, Any]]:
    direction = _infer_direction(text)
    if direction is None:
        return None
    # 相同：两组下降一样多 / 下降幅度相同
    if re.search(r"两组|两者|A\s*[、,和与]\s*B", text) and re.search(r"相同|一样|一致|差不多", text):
        return make_fact("change_compare", {"more": "same", "direction": direction})
    if re.search(r"(?:幅度|降幅|跌幅|升幅|涨幅|变化)", text) and re.search(r"相同|一样|一致", text):
        return make_fact("change_compare", {"more": "same", "direction": direction})
    # A 的降幅比 B 大 / A 比 B 降得多
    m = re.search(
        r"(?P<g1>[AB])\s*(?:组)?[^。]{0,8}?(?:的)?(?:下降|上升|降|升|掉|跌|涨|变化)?(?:幅度|降幅|跌幅|升幅|涨幅)?"
        r"[^。]{0,4}?比\s*(?P<g2>[AB])\s*(?:组)?[^。]{0,8}?(?:下降|上升|降|升|掉|跌|涨|变化)?(?:幅度|降幅|跌幅|升幅|涨幅)?"
        r"[^。]{0,4}?(?P<word>多|大|快|少|小|慢)",
        text,
        re.I,
    )
    if m:
        g1, g2 = m.group("g1").upper(), m.group("g2").upper()
        if m.group("word") in ("多", "大", "快"):
            return make_fact("change_compare", {"more": g1, "direction": direction})
        if m.group("word") in ("少", "小", "慢"):
            return make_fact("change_compare", {"more": g2, "direction": direction})
    # A 下降得更多 / A 掉得更明显 / A 降得更陡
    m2 = re.search(
        r"(?P<g>[AB])\s*(?:组)?[^。]{0,10}?(?:下降|上升|降|升|掉|跌|涨|减少|增加)[^。]{0,6}?"
        r"(?:得\s*(?:更)?(?:多|大|快|陡|明显|少|小|慢)|(?:更|较)(?:多|大|快|陡|明显))",
        text,
        re.I,
    )
    if m2:
        g = m2.group("g").upper()
        if re.search(r"少|小|慢", m2.group(0)):
            other = "B" if g == "A" else "A"
            return make_fact("change_compare", {"more": other, "direction": direction})
        return make_fact("change_compare", {"more": g, "direction": direction})
    # A 没 B 多 / A 不如 B 明显
    m4 = re.search(
        r"(?P<g1>[AB])\s*(?:组)?[^。]{0,12}?(?:没|没有|不如)\s*(?P<g2>[AB])\s*(?:组)?[^。]{0,8}?(?:多|大|快|陡|明显)",
        text,
        re.I,
    )
    if m4:
        return make_fact("change_compare", {"more": m4.group("g2").upper(), "direction": direction})
    # A 的降幅比 C 大（上面已覆盖）；A 的降幅最大
    m3 = re.search(r"(?P<g>[AB])\s*(?:组)?[^。]{0,6}?(?:的)?(?:降幅|跌幅|升幅|涨幅|下降幅度|上升幅度|变化幅度)[^。]{0,4}?(?:更大|最大|最多)", text, re.I)
    if m3:
        return make_fact("change_compare", {"more": m3.group("g").upper(), "direction": direction})
    return None


def _rule_flat(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"没(?:有)?(?:变化|变)|不变|持平|一样|相同", text):
        return None
    m = re.search(r"(?P<g>[AB])\s*组?", text, re.I)
    if not m:
        return None
    week = _find_first_week(text)
    if week is None or week not in (2, 3, 4, 5):
        return None
    return make_fact("flat_week", {"group": m.group("g").upper(), "week": week})


def _rule_weekly_trend(text: str) -> Optional[Dict[str, Any]]:
    if not re.search(r"每周|每一周|逐周|每个周|周周|各周", text):
        return None
    if not re.search(r"比\s*(?:上一周|上周|前一周)|环比|逐周|周周", text):
        # 「每周都在增加」这种也认
        if not re.search(r"每(?:一)?周|逐周", text):
            return None
    direction = _infer_direction(text)
    if direction is None:
        if re.search(r"比\s*(?:上一周|上周|前一周)[^。]{0,8}?(?:多|高|增加|涨)", text):
            direction = "up"
        elif re.search(r"比\s*(?:上一周|上周|前一周)[^。]{0,8}?(?:少|低|减少|降)", text):
            direction = "down"
    if direction is None:
        return None
    groups = _group_from_mentions(text, "both")
    return make_fact("weekly_trend", {"groups": groups, "direction": direction})


def _rule_trend(text: str) -> Optional[Dict[str, Any]]:
    direction = _infer_direction(text)
    if direction is None:
        return None
    groups = _group_from_mentions(text, "both")
    return make_fact("trend", {"groups": groups, "direction": direction})


# 顺序即优先级：具体关系在前，泛化趋势在最后。
_RULES = (
    _rule_shape,
    _rule_peak_same,
    _rule_peak_order,
    _rule_peak_week,
    _rule_from_week_lead,
    _rule_always_lead,
    _rule_first_lead,
    _rule_start_lead,
    _rule_gap,
    _rule_change_compare,
    _rule_flat,
    _rule_weekly_trend,
    _rule_trend,
)

# 这些子句是在补充上下文/修辞，不像可核对的关系，不提示「无法判断」。
_SOFT_CLAUSES = re.compile(
    r"^(?:其实|所以|因此|但是|不过|而且|然后|另外|总之|简单说|也就是说|比如说|比如|例如|总之|反正|对吧|你看|我觉得)$"
)


def extract_facts(text: str) -> Dict[str, Any]:
    """本地规则抽取。返回 ``{"facts", "unsupported", "clauses"}``。

    只依赖讲者文本，不接触任何图表数据（隔离验收的一部分）。
    """
    normalized = _norm_text(text)
    clauses = _split_clauses(normalized)
    facts: List[Dict[str, Any]] = []
    unsupported: List[str] = []
    seen: set = set()

    for clause in clauses:
        matched = False
        for rule in _RULES:
            fact = rule(clause)
            if fact:
                key = fact_key(fact)
                if key not in seen:
                    seen.add(key)
                    fact["quote"] = clause
                    facts.append(fact)
                matched = True
                break
        if not matched:
            if _SOFT_CLAUSES.match(clause):
                continue
            unsupported.append(clause)

    # 整句里既没有任何关系、也没有被判定为修辞的子句，归入无法判断
    if not facts and clauses:
        unsupported = clauses if not unsupported else unsupported
    return {"facts": facts, "unsupported": unsupported, "clauses": clauses}


def parse_model_facts(
    model_json: Dict[str, Any], source_text: str
) -> Dict[str, Any]:
    """把在线模型返回的 JSON 归一化成与本地规则相同的 fact 列表。"""
    facts: List[Dict[str, Any]] = []
    unsupported: List[str] = []
    seen: set = set()
    raw_facts = model_json.get("facts") if isinstance(model_json, dict) else None
    raw_unsupported = model_json.get("unsupported") if isinstance(model_json, dict) else None
    if isinstance(raw_unsupported, list):
        unsupported.extend(str(x) for x in raw_unsupported if str(x).strip())
    if not isinstance(raw_facts, list):
        return {"facts": [], "unsupported": unsupported or [source_text], "clauses": []}

    for item in raw_facts:
        if not isinstance(item, dict):
            continue
        type_ = item.get("type")
        params = item.get("params")
        fact = normalize_fact(str(type_), params if isinstance(params, dict) else {})
        if not fact:
            unsupported.append(f"模型给出了不支持的关系：{type_}")
            continue
        quote = item.get("quote")
        if isinstance(quote, str) and quote.strip() and quote in source_text:
            fact["quote"] = quote.strip()
        key = fact_key(fact)
        if key not in seen:
            seen.add(key)
            facts.append(fact)
    return {"facts": facts, "unsupported": unsupported, "clauses": []}


# ---------------------------------------------------------------------------
# 模型抽取说明（固定、与图表数据无关；隔离验收要求四次请求正文逐字相同）
# ---------------------------------------------------------------------------

RELATION_SCHEMA_TEXT = """
固定关系定义（只能使用这些 type，params 字段一个都不能多、不能少）：
1. trend：整体首末周升降。params={"groups":"both|A|B","direction":"up|down"}
2. weekly_trend：每周都比上一周升/降。params={"groups":"both|A|B","direction":"up|down"}
3. start_lead：第 1 周谁更高。params={"group":"A|B"}
4. always_lead：全程严格高于另一组。params={"group":"A|B"}
5. first_lead_week：某组第一次严格超过另一组的周次。params={"group":"A|B","week":1|2|3|4|5}
6. shape：先升后降。params={"groups":"both|A|B","shape":"rise_then_fall"}
7. peak_week：某组最高值所在周。params={"group":"A|B","week":1|2|3|4|5}
8. peak_order：哪组更早达到最高值（严格早）。params={"earlier":"A|B"}
9. peak_same：两组最高值在同一周。params={}
10. gap_trend：两组差距（A-B）扩大/缩小。params={"direction":"wider|narrower"}
11. change_compare：升降幅度谁更大。params={"more":"A|B|same","direction":"up|down"}
12. flat_week：某组在第 week 周与上一周持平。params={"group":"A|B","week":2|3|4|5}
""".strip()

EXTRACTION_SYSTEM_PROMPT = """你是一个「背对背讲图」练习的听众。你看不到任何图，只能读到讲者的一句话。
请只把讲者明确说出的关系提取成固定事实，不要猜测、不要补充他没说的内容。

输出要求：
- 只输出一个 JSON 对象，不要输出解释、Markdown 或代码块。
- 格式：{"facts":[{"type":"...","params":{...},"quote":"讲者原话中的连续片段"}],"unsupported":["无法判断的片段"]}
- type 与 params 必须严格来自下面的固定定义；不合法或不确定就放进 unsupported。
- 特别地：「A 比 B 高」这类没有时间范围的比较，放进 unsupported，不要猜。
- 「两组每周都比上周多」属于 weekly_trend；「整体在上升」属于 trend；两者不要混。
- 说「先升后降」属于 shape；单说「在上升」属于 trend。

""" + RELATION_SCHEMA_TEXT


def build_llm_messages(text: str) -> List[Dict[str, str]]:
    """构造送往模型的 messages。

    这是隔离验收的关键函数：只有固定抽取说明 + 讲者原话，没有任何目标图、
    候选顺序、图表数列或谜底。请勿在此函数中加入任何会话字段。
    """
    return [
        {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
        {"role": "user", "content": "讲者原话：" + text},
    ]


__all__ = [
    "DATA_PATH",
    "FACT_SPECS",
    "FACT_TYPES",
    "FAMILY_TYPES",
    "load_data",
    "list_sets",
    "get_set",
    "set_public_meta",
    "chart_by_key",
    "fact_key",
    "normalize_fact",
    "make_fact",
    "describe_fact",
    "canonical_sentence",
    "evaluate_fact",
    "filter_candidates",
    "build_ask",
    "build_zero_reason",
    "manual_catalog",
    "quick_manual_catalog",
    "extract_facts",
    "parse_model_facts",
    "build_llm_messages",
    "RELATION_SCHEMA_TEXT",
    "EXTRACTION_SYSTEM_PROMPT",
]
