"""《立场人生》规则引擎。

只做三件事：

1. 读取并校验案例 JSON（结构、编号引用完整性）；
2. 按「首票 + 现场处置」计算本局的角色、公告、群反应和影响记录；
3. 为每个页面组装视图数据，并给出本分支对应的预审追问。

不依赖 Flask，可直接用 pytest 测试。页面只负责渲染这里算出来的结果。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

IMPACT_STATUSES = ("confirmed", "sent", "pending")
STEPS = ("vote", "act", "result", "reflect", "review")
REVISE_CHOICES = ("keep", "condition", "switch")

STATUS_LABELS = {
    "confirmed": "已发生",
    "sent": "已发出",
    "pending": "待确认",
}


class CaseError(ValueError):
    """案例配置不合法。"""


class StateError(ValueError):
    """本局状态不合法，例如没投票就访问换位页。"""


# ---------------------------------------------------------------- 案例加载与校验


def load_case(path: str) -> Dict[str, Any]:
    """读取案例 JSON 并做一次完整校验。"""
    with open(path, encoding="utf-8") as json_file:
        case = json.load(json_file)
    validate_case(case)
    return case


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise CaseError(message)


def _check_id(item: Any, where: str) -> str:
    _require(isinstance(item, dict), where + " 应为对象")
    _require(isinstance(item.get("id"), str) and item["id"], where + " 缺少 id")
    return item["id"]


def _validate_impact(impact: Any, where: str) -> None:
    _check_id(impact, where + " 的影响记录")
    _require(isinstance(impact.get("person"), str) and impact["person"], where + " 的影响缺少 person")
    _require(impact.get("status") in IMPACT_STATUSES, where + " 的影响状态不合法：" + str(impact.get("status")))
    _require(isinstance(impact.get("text"), str) and impact["text"], where + " 的影响缺少 text")


def validate_case(case: Any) -> None:
    """校验案例结构与编号引用。任何内容错配都在启动时暴露，而不是等玩家点出来。"""
    _require(isinstance(case, dict), "案例应为 JSON 对象")
    _require(isinstance(case.get("id"), str) and case["id"], "案例缺少 id")
    _require(isinstance(case.get("title"), str) and case["title"], "案例缺少 title")

    event = case.get("event")
    _require(isinstance(event, dict), "案例缺少 event")
    review = event.get("review")
    _require(isinstance(review, dict), "event.review 缺失")
    _require(review.get("id"), "event.review 缺少 id")
    _require(review.get("status") == "pending", "event.review 状态必须是 pending（四条路径都待核实）")
    _require(event.get("opening_message", {}).get("id"), "event.opening_message 缺少 id")

    rules = case.get("rules")
    _require(isinstance(rules, list) and len(rules) == 2, "首演版本要求恰好两条规则")
    rule_ids = set()
    action_ids = set()
    for rule in rules:
        rule_id = _check_id(rule, "规则")
        _require(rule_id not in rule_ids, "规则 id 重复：" + rule_id)
        rule_ids.add(rule_id)
        for field in ("label", "reason", "role"):
            _require(isinstance(rule.get(field), str) and rule[field], "规则 %s 缺少 %s" % (rule_id, field))
        _require(
            isinstance(rule.get("private_context"), list) and rule["private_context"],
            "规则 %s 缺少 private_context" % rule_id,
        )
        for name in ("public_notice", "public_reaction"):
            item = rule.get(name)
            _require(isinstance(item, dict), "规则 %s 缺少 %s" % (rule_id, name))
            _check_id(item, "规则 %s 的 %s" % (rule_id, name))
            _require(isinstance(item.get("kind"), str) and item["kind"], "规则 %s 的 %s 缺少 kind" % (rule_id, name))
            _require(isinstance(item.get("text"), str) and item["text"], "规则 %s 的 %s 缺少 text" % (rule_id, name))
        _validate_impact(rule.get("impact"), "规则 %s" % rule_id)
        actions = rule.get("actions")
        _require(isinstance(actions, list) and len(actions) == 2, "规则 %s 要求恰好两个动作" % rule_id)
        for action in actions:
            action_id = _check_id(action, "规则 %s 的动作" % rule_id)
            _require(action_id not in action_ids, "动作 id 重复：" + action_id)
            action_ids.add(action_id)
            _require(isinstance(action.get("label"), str) and action["label"], "动作 %s 缺少 label" % action_id)
            impacts = action.get("impacts")
            _require(isinstance(impacts, list) and impacts, "动作 %s 至少需要一条影响" % action_id)
            for impact in impacts:
                _validate_impact(impact, "动作 %s" % action_id)

    reflection = case.get("reflection")
    _require(isinstance(reflection, dict), "缺少 reflection")
    _require(isinstance(reflection.get("question"), str) and reflection["question"], "reflection 缺少 question")
    followups = reflection.get("followups")
    _require(isinstance(followups, list) and followups, "reflection 缺少 followups")

    evidence = evidence_index(case)
    followup_ids = set()
    for followup in followups:
        followup_id = _check_id(followup, "追问")
        _require(followup_id not in followup_ids, "追问 id 重复：" + followup_id)
        followup_ids.add(followup_id)
        _require(isinstance(followup.get("question"), str) and followup["question"], "追问 %s 缺少 question" % followup_id)
        rule_id = followup.get("rule_id")
        action_id = followup.get("action_id")
        if rule_id is not None:
            _require(rule_id in rule_ids, "追问 %s 的 rule_id 不存在" % followup_id)
        if action_id is not None:
            _require(action_id in action_ids, "追问 %s 的 action_id 不存在" % followup_id)
        evidence_ids = followup.get("evidence_ids")
        _require(isinstance(evidence_ids, list) and evidence_ids, "追问 %s 缺少 evidence_ids" % followup_id)
        for evidence_id in evidence_ids:
            _require(evidence_id in evidence, "追问 %s 引用了不存在的依据：%s" % (followup_id, evidence_id))
    _require(reflection.get("fallback_id") in followup_ids, "reflection.fallback_id 不在 followups 中")

    variant = reflection.get("variant")
    if variant is not None:
        _require(
            isinstance(variant.get("added_notice_sentence"), str) and variant["added_notice_sentence"],
            "变式缺少 added_notice_sentence",
        )
        _require(isinstance(variant.get("question"), str) and variant["question"], "变式缺少 question")

    sources = case.get("sources")
    if sources is not None:
        _require(isinstance(sources, dict), "sources 应为对象")
        for answer in sources.get("answers") or []:
            _check_id(answer, "sources.answers")
            _require(answer.get("status") in ("pending", "verified"), "知乎回答状态不合法：" + str(answer.get("status")))
            if answer.get("status") == "verified":
                _require(
                    answer.get("author") and answer.get("url"),
                    "已核对的知乎回答需要作者与直达链接：" + answer["id"],
                )
        for reference in sources.get("references") or []:
            _check_id(reference, "sources.references")
            _require(
                reference.get("status") in ("pending", "verified"),
                "参照材料状态不合法：" + str(reference.get("status")),
            )
            if reference.get("status") == "verified":
                _require(reference.get("url"), "已核对的参照材料需要链接：" + reference["id"])


def evidence_index(case: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """把所有可回看的依据编号汇总成索引，供追问引用与页面渲染。"""
    evidence: Dict[str, Dict[str, Any]] = {}

    def add(item: Dict[str, Any], kind: str) -> None:
        item_id = item.get("id")
        _require(item_id and item_id not in evidence, "依据 id 缺失或重复：" + str(item_id))
        record = dict(item)
        record["_kind"] = kind
        evidence[item_id] = record

    add(case["event"]["review"], "review")
    add(case["event"]["opening_message"], "member_speculation")
    for rule in case["rules"]:
        add(rule["public_notice"], "club_notice")
        add(rule["public_reaction"], "member_speculation")
        add(rule["impact"], "impact")
        for action in rule["actions"]:
            for impact in action["impacts"]:
                add(impact, "impact")
    return evidence


# ---------------------------------------------------------------- 一局的状态变化


def initial_state(case_id: str) -> Dict[str, Any]:
    return {
        "case_id": case_id,
        "step": "vote",
        "rule_id": None,
        "action_id": None,
        "vote_note": "",
        "act_note": "",
        "reflect_text": "",
        "supplement_text": "",
        "revise": None,
        "variant_on": False,
        "variant_note": "",
    }


def get_rule(case: Dict[str, Any], rule_id: Optional[str]) -> Dict[str, Any]:
    for rule in case["rules"]:
        if rule["id"] == rule_id:
            return rule
    raise StateError("未知规则：" + str(rule_id))


def get_action(case: Dict[str, Any], rule_id: str, action_id: Optional[str]) -> Dict[str, Any]:
    rule = get_rule(case, rule_id)
    for action in rule["actions"]:
        if action["id"] == action_id:
            return action
    raise StateError("动作 %s 不属于规则 %s" % (action_id, rule_id))


def other_rule(case: Dict[str, Any], rule_id: str) -> Optional[Dict[str, Any]]:
    for rule in case["rules"]:
        if rule["id"] != rule_id:
            return rule
    return None


def _clean(text: Any, limit: int) -> str:
    return (text or "").strip()[:limit]


def apply_vote(case: Dict[str, Any], state: Dict[str, Any], rule_id: str, vote_note: str = "") -> Dict[str, Any]:
    get_rule(case, rule_id)
    state = dict(state)
    state.update(step="act", rule_id=rule_id, action_id=None, vote_note=_clean(vote_note, 200))
    return state


def apply_action(
    case: Dict[str, Any], state: Dict[str, Any], action_id: str, act_note: str = ""
) -> Dict[str, Any]:
    if state.get("step") != "act" or not state.get("rule_id"):
        raise StateError("还没有完成首票，不能做现场处置")
    action = get_action(case, state["rule_id"], action_id)
    state = dict(state)
    state.update(step="result", action_id=action["id"], act_note=_clean(act_note, 200))
    return state


def go_to_reflect(case: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    if state.get("step") != "result":
        raise StateError("当前不是处置结果步骤")
    state = dict(state)
    state["step"] = "reflect"
    return state


def apply_reflection(case: Dict[str, Any], state: Dict[str, Any], text: str) -> Dict[str, Any]:
    if state.get("step") != "reflect":
        raise StateError("当前不是写解释的步骤")
    text = (text or "").strip()
    if not text:
        raise StateError("先写一句你的解释，再展开复盘")
    state = dict(state)
    state.update(step="review", reflect_text=text[:500])
    return state


def apply_supplement(case: Dict[str, Any], state: Dict[str, Any], text: str) -> Dict[str, Any]:
    if state.get("step") != "review":
        raise StateError("还没有到复盘步骤")
    state = dict(state)
    state["supplement_text"] = _clean(text, 500)
    return state


def apply_revise(
    case: Dict[str, Any], state: Dict[str, Any], choice: str, condition_text: str = ""
) -> Dict[str, Any]:
    if state.get("step") != "review":
        raise StateError("还没有到复盘步骤")
    if choice not in REVISE_CHOICES:
        raise StateError("未知的改票选项：" + str(choice))
    rule = get_rule(case, state.get("rule_id"))
    other = other_rule(case, rule["id"])
    if choice == "switch" and other is None:
        raise StateError("没有可改投的规则")
    if choice == "condition" and not _clean(condition_text, 200):
        raise StateError("选择「加一个条件」时，请写清补的是什么条件")
    state = dict(state)
    state["revise"] = {
        "choice": choice,
        "condition_text": _clean(condition_text, 200),
        "rule_id": rule["id"],
        "other_rule_id": other["id"] if other else None,
        "other_rule_label": other["label"] if other else None,
    }
    return state


def apply_variant(
    case: Dict[str, Any], state: Dict[str, Any], on: bool, note: Optional[str] = None
) -> Dict[str, Any]:
    if state.get("step") != "review":
        raise StateError("单条件变式在复盘页展开")
    if not case["reflection"].get("variant"):
        raise StateError("本案例没有单条件变式")
    state = dict(state)
    state["variant_on"] = bool(on)
    if note is not None:
        state["variant_note"] = _clean(note, 300)
    return state


def reset_state(case: Dict[str, Any]) -> Dict[str, Any]:
    return initial_state(case["id"])


# ---------------------------------------------------------------- 追问选择


def followup_candidates(case: Dict[str, Any], rule_id: str, action_id: str) -> List[Dict[str, Any]]:
    """本分支可用的追问：动作专属 > 规则专属 > 任意分支。"""
    candidates = []
    for followup in case["reflection"]["followups"]:
        if followup.get("action_id") == action_id:
            candidates.append(followup)
        elif followup.get("rule_id") == rule_id:
            candidates.append(followup)
        elif not followup.get("rule_id") and not followup.get("action_id"):
            candidates.append(followup)
    return candidates


def preset_followup(case: Dict[str, Any], rule_id: str, action_id: str) -> Dict[str, Any]:
    """阶段 1 的预写追问：优先动作专属，其次规则专属，最后兜底。

    阶段 2 接入真实模型后，模型从 followup_candidates() 里选一个编号，
    本函数仍作为模型失败时的降级内容。
    """
    candidates = followup_candidates(case, rule_id, action_id)
    for followup in candidates:
        if followup.get("action_id") == action_id:
            return followup
    for followup in candidates:
        if followup.get("rule_id") == rule_id:
            return followup
    fallback_id = case["reflection"]["fallback_id"]
    for followup in candidates:
        if followup["id"] == fallback_id:
            return followup
    raise StateError("本分支没有可用追问")


# ---------------------------------------------------------------- 视图组装


def _rule_card(rule: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": rule["id"], "label": rule["label"], "reason": rule["reason"]}


def _impact_view(impact: Dict[str, Any], trigger: str) -> Dict[str, Any]:
    return {
        "id": impact["id"],
        "person": impact["person"],
        "status": impact["status"],
        "status_label": STATUS_LABELS.get(impact["status"], impact["status"]),
        "text": impact["text"],
        "trigger": trigger,
    }


def branch_impacts(case: Dict[str, Any], rule: Dict[str, Any], action: Dict[str, Any]) -> List[Dict[str, Any]]:
    impacts = [_impact_view(rule["impact"], "首票生效")]
    impacts += [_impact_view(item, "现场处置") for item in action["impacts"]]
    return impacts


def evidence_card(case: Dict[str, Any], evidence_id: str) -> Dict[str, Any]:
    record = evidence_index(case)[evidence_id]
    kind = record["_kind"]
    if kind == "review":
        label, status_label = "本局核对记录", "待核实"
    elif kind == "club_notice":
        label, status_label = "公开公告", None
    elif kind == "impact":
        label = "本局记录"
        status_label = STATUS_LABELS.get(record.get("status"), record.get("status"))
    else:
        label, status_label = "群成员猜测", None
    return {
        "id": evidence_id,
        "kind": kind,
        "label": label,
        "status": record.get("status"),
        "status_label": status_label,
        "text": record["text"],
    }


def build_view(case: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    """按当前步骤组装模板所需数据。所有文案都来自案例 JSON。"""
    step = state.get("step")
    if step not in STEPS:
        raise StateError("未知步骤：" + str(step))
    view: Dict[str, Any] = {
        "step": step,
        "case": case,
        "title": case["title"],
        "fictional_note": case.get("fictional_note", ""),
    }

    if step == "vote":
        view.update(
            {
                "event": case["event"],
                "rules": [_rule_card(rule) for rule in case["rules"]],
                "review": case["event"]["review"],
            }
        )
        return view

    if not state.get("rule_id"):
        raise StateError("缺少首票")
    rule = get_rule(case, state["rule_id"])

    if step == "act":
        view.update(
            {
                "rule": _rule_card(rule),
                "role": rule["role"],
                "private_context": rule["private_context"],
                "review": case["event"]["review"],
                "actions": [{"id": action["id"], "label": action["label"]} for action in rule["actions"]],
            }
        )
        return view

    if not state.get("action_id"):
        raise StateError("缺少现场处置")
    action = get_action(case, state["rule_id"], state["action_id"])
    action_card = {"id": action["id"], "label": action["label"]}

    if step == "result":
        view.update(
            {
                "rule": _rule_card(rule),
                "role": rule["role"],
                "action": action_card,
                "notice": rule["public_notice"],
                "reaction": rule["public_reaction"],
                "review": case["event"]["review"],
                "impacts": branch_impacts(case, rule, action),
            }
        )
        return view

    if step == "reflect":
        view.update(
            {
                "rule": _rule_card(rule),
                "role": rule["role"],
                "action": action_card,
                "reflection_question": case["reflection"]["question"],
                "reflect_text": state.get("reflect_text", ""),
            }
        )
        return view

    followup = preset_followup(case, rule["id"], action["id"])
    view.update(
        {
            "rule": _rule_card(rule),
            "role": rule["role"],
            "action": action_card,
            "vote_note": state.get("vote_note", ""),
            "act_note": state.get("act_note", ""),
            "reflect_text": state.get("reflect_text", ""),
            "supplement_text": state.get("supplement_text", ""),
            "opening_message": case["event"]["opening_message"],
            "notice": rule["public_notice"],
            "reaction": rule["public_reaction"],
            "review": case["event"]["review"],
            "impacts": branch_impacts(case, rule, action),
            "followup": {
                "id": followup["id"],
                "question": followup["question"],
                "evidence": [
                    evidence_card(case, evidence_id) for evidence_id in followup["evidence_ids"]
                ],
            },
            "sources": case.get("sources") or {},
            "revise": state.get("revise"),
            "other_rule": other_rule(case, rule["id"]),
            "variant": case["reflection"].get("variant"),
            "variant_on": state.get("variant_on", False),
            "variant_note": state.get("variant_note", ""),
            "reflection_question": case["reflection"]["question"],
        }
    )
    return view
