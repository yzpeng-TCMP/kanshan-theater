"""规则引擎测试：四条路径、状态变化、追问选择与配置校验。"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

import engine

CASE_PATH = Path(__file__).resolve().parents[1] / "cases" / "club_report.json"


@pytest.fixture()
def case():
    return engine.load_case(str(CASE_PATH))


def branch(case, rule_id, action_id):
    state = engine.initial_state(case["id"])
    state = engine.apply_vote(case, state, rule_id)
    state = engine.apply_action(case, state, action_id)
    return state


# ---------------------------------------------------------------- 案例与四条路径


def test_real_case_loads(case):
    assert case["id"] == "club_report"
    assert len(case["rules"]) == 2
    assert all(len(rule["actions"]) == 2 for rule in case["rules"])


@pytest.mark.parametrize(
    "rule_id, action_id, expected_ids, expected_statuses",
    [
        (
            "reassign",
            "handoff_stay",
            ["roster_changed", "handoff_received", "setup_covered"],
            ["confirmed", "confirmed", "confirmed"],
        ),
        (
            "reassign",
            "handoff_exit",
            ["roster_changed", "exit_handoff_received", "setup_unfilled"],
            ["confirmed", "confirmed", "pending"],
        ),
        (
            "retain",
            "request_regroup",
            ["contact_rerouted", "regroup_requested", "regroup_pending"],
            ["confirmed", "sent", "pending"],
        ),
        (
            "retain",
            "withdraw_signup",
            ["contact_rerouted", "signup_withdrawn", "waitlist_notified"],
            ["confirmed", "confirmed", "sent"],
        ),
    ],
)
def test_four_branches_impacts(case, rule_id, action_id, expected_ids, expected_statuses):
    state = branch(case, rule_id, action_id)
    view = engine.build_view(case, state)
    assert [impact["id"] for impact in view["impacts"]] == expected_ids
    assert [impact["status"] for impact in view["impacts"]] == expected_statuses


def test_review_status_pending_on_all_four_paths(case):
    for rule in case["rules"]:
        for action in rule["actions"]:
            view = engine.build_view(case, branch(case, rule["id"], action["id"]))
            assert view["review"]["id"] == "review_status"
            assert view["review"]["status"] == "pending"


def test_same_rule_keeps_notice_and_role_across_actions(case):
    for rule in case["rules"]:
        first, second = rule["actions"]
        a = engine.build_view(case, branch(case, rule["id"], first["id"]))
        b = engine.build_view(case, branch(case, rule["id"], second["id"]))
        assert a["notice"] == b["notice"]
        assert a["reaction"] == b["reaction"]
        assert a["role"] == b["role"]
        assert [impact["id"] for impact in a["impacts"]] != [impact["id"] for impact in b["impacts"]]


def test_different_rules_change_notice_role_and_actions(case):
    rule_a, rule_b = case["rules"]
    action_a = rule_a["actions"][0]
    action_b = rule_b["actions"][0]
    view_a = engine.build_view(case, branch(case, rule_a["id"], action_a["id"]))
    view_b = engine.build_view(case, branch(case, rule_b["id"], action_b["id"]))
    assert view_a["notice"]["id"] != view_b["notice"]["id"]
    assert view_a["reaction"]["id"] != view_b["reaction"]["id"]
    assert view_a["role"] != view_b["role"]


def test_action_must_belong_to_rule(case):
    state = engine.initial_state(case["id"])
    state = engine.apply_vote(case, state, "reassign")
    with pytest.raises(engine.StateError):
        engine.apply_action(case, state, "request_regroup")


# ---------------------------------------------------------------- 状态机


def test_state_machine_happy_path(case):
    state = engine.initial_state(case["id"])
    assert engine.build_view(case, state)["step"] == "vote"

    state = engine.apply_vote(case, state, "reassign", "先保护现场参与")
    assert engine.build_view(case, state)["step"] == "act"

    state = engine.apply_action(case, state, "handoff_exit", "交接后退出")
    assert engine.build_view(case, state)["step"] == "result"

    state = engine.go_to_reflect(case, state)
    assert engine.build_view(case, state)["step"] == "reflect"

    state = engine.apply_reflection(case, state, "都换领队了，投诉肯定查实了")
    view = engine.build_view(case, state)
    assert view["step"] == "review"
    assert view["reflect_text"] == "都换领队了，投诉肯定查实了"


def test_reflection_requires_text(case):
    state = engine.go_to_reflect(case, branch(case, "reassign", "handoff_stay"))
    with pytest.raises(engine.StateError):
        engine.apply_reflection(case, state, "   ")


def test_cannot_act_before_vote(case):
    state = engine.initial_state(case["id"])
    with pytest.raises(engine.StateError):
        engine.apply_action(case, state, "handoff_stay")


def test_cannot_reflect_before_result(case):
    state = engine.initial_state(case["id"])
    with pytest.raises(engine.StateError):
        engine.go_to_reflect(case, state)


def test_supplement_requires_review_step(case):
    state = branch(case, "reassign", "handoff_stay")
    with pytest.raises(engine.StateError):
        engine.apply_supplement(case, state, "补写")

    state = engine.apply_reflection(case, engine.go_to_reflect(case, state), "原话")
    state = engine.apply_supplement(case, state, "公告确认本场换了领队，投诉仍待核实")
    view = engine.build_view(case, state)
    assert view["supplement_text"] == "公告确认本场换了领队，投诉仍待核实"
    assert view["reflect_text"] == "原话"


def test_revise_options_are_validated(case):
    state = engine.go_to_reflect(case, branch(case, "retain", "request_regroup"))
    state = engine.apply_reflection(case, state, "人没换，他们就没做任何安排")

    with pytest.raises(engine.StateError):
        engine.apply_revise(case, state, "unknown")
    with pytest.raises(engine.StateError):
        engine.apply_revise(case, state, "condition", "")

    state = engine.apply_revise(case, state, "condition", "如果核查超过三天就必须换人")
    view = engine.build_view(case, state)
    assert view["revise"]["choice"] == "condition"
    assert view["revise"]["condition_text"] == "如果核查超过三天就必须换人"


def test_switch_revise_records_other_rule(case):
    state = engine.go_to_reflect(case, branch(case, "reassign", "handoff_exit"))
    state = engine.apply_reflection(case, state, "退出就是承认了")
    state = engine.apply_revise(case, state, "switch")
    view = engine.build_view(case, state)
    assert view["revise"]["choice"] == "switch"
    assert view["revise"]["other_rule_id"] == "retain"


def test_variant_toggle_and_note(case):
    state = engine.go_to_reflect(case, branch(case, "reassign", "handoff_exit"))
    state = engine.apply_reflection(case, state, "退出就是承认了")
    state = engine.apply_variant(case, state, True, "公告只说明本场安排")
    view = engine.build_view(case, state)
    assert view["variant_on"] is True
    assert view["variant_note"] == "公告只说明本场安排"
    assert "相关情况仍在独立核实" in view["variant"]["added_notice_sentence"]


def test_replay_resets_local_state(case):
    state = engine.go_to_reflect(case, branch(case, "retain", "withdraw_signup"))
    state = engine.apply_reflection(case, state, "候补肯定已经补进来了")
    state = engine.apply_supplement(case, state, "补写")
    reset = engine.reset_state(case)
    assert reset["step"] == "vote"
    assert reset["rule_id"] is None
    assert reset["reflect_text"] == ""


# ---------------------------------------------------------------- 追问


def test_followup_mapping_per_branch(case):
    expected = {
        ("reassign", "handoff_stay"): "changed_is_proven",
        ("reassign", "handoff_exit"): "exit_is_proof",
        ("retain", "request_regroup"): "regroup_is_confirmed",
        ("retain", "withdraw_signup"): "waitlist_is_accepted",
    }
    for (rule_id, action_id), followup_id in expected.items():
        assert engine.preset_followup(case, rule_id, action_id)["id"] == followup_id


def test_followup_candidates_include_rule_and_global(case):
    ids = [item["id"] for item in engine.followup_candidates(case, "retain", "request_regroup")]
    assert ids == ["unchanged_is_inaction", "regroup_is_confirmed", "what_can_be_known"]


def test_followup_evidence_ids_all_resolve(case):
    evidence = engine.evidence_index(case)
    for followup in case["reflection"]["followups"]:
        for evidence_id in followup["evidence_ids"]:
            assert evidence_id in evidence


def test_followup_evidence_cards_render(case):
    state = engine.go_to_reflect(case, branch(case, "reassign", "handoff_exit"))
    state = engine.apply_reflection(case, state, "退出就是承认了")
    view = engine.build_view(case, state)
    assert view["followup"]["id"] == "exit_is_proof"
    labels = [card["label"] for card in view["followup"]["evidence"]]
    assert "本局记录" in labels
    assert "本局核对记录" in labels
    review_card = [card for card in view["followup"]["evidence"] if card["kind"] == "review"][0]
    assert review_card["status_label"] == "待核实"


# ---------------------------------------------------------------- 配置校验


def test_rejects_wrong_rule_count(case):
    broken = copy.deepcopy(case)
    broken["rules"] = broken["rules"][:1]
    with pytest.raises(engine.CaseError):
        engine.validate_case(broken)


def test_rejects_followup_with_missing_evidence(case):
    broken = copy.deepcopy(case)
    broken["reflection"]["followups"][0]["evidence_ids"] = ["not_exists"]
    with pytest.raises(engine.CaseError):
        engine.validate_case(broken)


def test_rejects_non_pending_review(case):
    broken = copy.deepcopy(case)
    broken["event"]["review"]["status"] = "confirmed"
    with pytest.raises(engine.CaseError):
        engine.validate_case(broken)


def test_rejects_duplicate_action_ids(case):
    broken = copy.deepcopy(case)
    broken["rules"][1]["actions"][0]["id"] = broken["rules"][0]["actions"][0]["id"]
    with pytest.raises(engine.CaseError):
        engine.validate_case(broken)


def test_rejects_bad_fallback(case):
    broken = copy.deepcopy(case)
    broken["reflection"]["fallback_id"] = "not_exists"
    with pytest.raises(engine.CaseError):
        engine.validate_case(broken)


# ---------------------------------------------------------------- 材料状态


def test_sources_state_is_honest(case):
    sources = case["sources"]
    pending_answers = [answer for answer in sources["answers"] if answer["status"] == "pending"]
    assert len(pending_answers) == 2
    assert all(answer["url"] is None for answer in pending_answers)
    verified = [ref for ref in sources["references"] if ref["status"] == "verified"]
    assert len(verified) == 3
    assert all(ref["url"].startswith("https://") for ref in verified)
