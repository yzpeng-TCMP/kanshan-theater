"""两幕领域校验（可达性、uses_change_id、引用闭合、归因/剧透、缺口）离线测试。"""

from __future__ import annotations

from copy import deepcopy

from generation.presets import get_preset_input
from generation.validators import (
    validate_gap_review_result,
    validate_input_package,
    validate_output_contract,
    validate_ready_domain,
    validate_review_result,
)
from tests.generation_fixtures import (
    make_assembled_ready_response,
    make_gap_example_01_response,
    make_valid_input,
    make_valid_ready_candidate,
    make_valid_ready_review,
)


def test_input_validation_normalizes_blank_reason_and_rejects_bad_inputs():
    pkg = make_valid_input(reason="   \n\t ")
    normalized, errors = validate_input_package(pkg)
    assert errors == []
    assert normalized is not None
    assert normalized["vote"]["reason"] is None

    bad_vote = make_valid_input(vote_stance_id="nonexistent")
    _, errs = validate_input_package(bad_vote)
    assert any("unknown_stance_id" in err for err in errs)

    dup_ev = make_valid_input()
    dup_ev["evidence"].append(deepcopy(dup_ev["evidence"][0]))
    _, errs = validate_input_package(dup_ev)
    assert any("duplicate_evidence_id" in err for err in errs)


def test_valid_ready_tree_passes_full_domain_and_contract_validation():
    pkg = make_valid_input()
    response = make_assembled_ready_response(input_pkg=pkg)
    assert validate_output_contract(response, pkg) == []


def test_gap_example_01_passes_perspective_gap_and_preserves_sources():
    gap_input = get_preset_input("gap-example-01")
    normalized, input_errors = validate_input_package(gap_input)
    assert input_errors == []
    assert normalized is not None

    gap_resp = make_gap_example_01_response()
    assert gap_resp["gaps"][0]["type"] == "perspective"
    assert gap_resp["source_ids"] == ["e1"]
    assert validate_output_contract(gap_resp, normalized) == []

    # 删掉 source_ids 导致没有保留可回查片段时应拒收
    dropped_sources = deepcopy(gap_resp)
    dropped_sources["source_ids"] = []
    errs = validate_output_contract(dropped_sources, normalized)
    assert errs


def test_rejects_cross_branch_uses_change_id():
    pkg = make_valid_input()
    cand = make_valid_ready_candidate()
    # 把第一分支的 act2.uses_change_id 错指向第二分支的 change.id
    cand["game"]["act1"]["options"][0]["act2"]["uses_change_id"] = "chg_ship"
    errs = validate_ready_domain(cand["game"], pkg)
    assert any("cross_branch_uses_change_id" in err for err in errs)


def test_rejects_fabricated_evidence_and_claim_ids():
    pkg = make_valid_input()

    # 1. 虚构片段编号
    cand_bad_ev = make_valid_ready_candidate()
    cand_bad_ev["game"]["claims"][0]["evidence_ids"] = ["e999"]
    errs_ev = validate_ready_domain(cand_bad_ev["game"], pkg)
    assert any("fabricated_evidence_id" in err for err in errs_ev)

    # 2. 虚构 claim 编号
    cand_bad_claim = make_valid_ready_candidate()
    cand_bad_claim["game"]["act1"]["options"][0]["act2"]["options"][0]["ending"][
        "claim_ids"
    ] = ["c999"]
    errs_claim = validate_ready_domain(cand_bad_claim["game"], pkg)
    assert any("fabricated_claim_id" in err for err in errs_claim)


def test_rejects_setting_only_or_summary_only_or_unmarked_composite():
    pkg = make_valid_input()

    # 1. 关键节点仅依赖 setting
    cand_setting = make_valid_ready_candidate()
    cand_setting["game"]["act1"]["options"][0]["change"]["claim_ids"] = ["c5"]
    errs_setting = validate_ready_domain(cand_setting["game"], pkg)
    assert any("setting_only_grounding" in err for err in errs_setting)

    # 2. 关键节点仅依赖 search_summary（e3）
    cand_summary = make_valid_ready_candidate()
    cand_summary["game"]["claims"].append(
        {
            "id": "c_sum",
            "text": "搜索摘要提到团队常在发布前犹豫。",
            "kind": "reported",
            "evidence_ids": ["e3"],
            "basis": None,
        }
    )
    cand_summary["game"]["act1"]["options"][1]["change"]["claim_ids"] = ["c_sum"]
    errs_sum = validate_ready_domain(cand_summary["game"], pkg)
    assert any("summary_only_grounding" in err for err in errs_sum)

    # 3. 多家庭材料未标明 is_composite
    cand_comp = make_valid_ready_candidate()
    cand_comp["game"]["role"]["is_composite"] = False
    errs_comp = validate_ready_domain(cand_comp["game"], pkg)
    assert any("composite_flag_mismatch" in err for err in errs_comp)

    # 4. 单条 reported 主张混写两个不同家庭
    cand_multi_rep = make_valid_ready_candidate()
    cand_multi_rep["game"]["claims"][0]["evidence_ids"] = ["e1", "e2"]
    errs_rep = validate_ready_domain(cand_multi_rep["game"], pkg)
    assert any("reported_multi_household" in err for err in errs_rep)


def test_rejects_target_stance_same_as_vote_and_tampered_sources():
    pkg = make_valid_input(vote_stance_id="side_a")
    cand = make_valid_ready_candidate()
    cand["game"]["role"]["target_stance_id"] = "side_a"
    errs = validate_ready_domain(cand["game"], pkg)
    assert any("target_stance_mismatch" in err for err in errs)

    resp = make_assembled_ready_response(input_pkg=pkg)
    resp["sources"][0]["url"] = "https://evil.example/tampered"
    errs_src = validate_output_contract(resp, pkg)
    assert any("source_tampered" in err for err in errs_src)


def test_review_validator_rejects_misattribution_and_premature_disclosure():
    pkg = make_valid_input()
    cand = make_valid_ready_candidate()

    valid_rev = make_valid_ready_review()
    assert validate_review_result(valid_rev, cand["game"], pkg) == []

    # 1. 错归因被复核拦截
    rev_misattr = make_valid_ready_review()
    rev_misattr["verdict"] = "reject"
    rev_misattr["issues"] = [
        {
            "category": "misattribution",
            "claim_ids": ["c1"],
            "evidence_ids": ["e1"],
            "reason": "把未压测风险金额错写为外部违约金。",
        }
    ]
    errs_misattr = validate_review_result(rev_misattr, cand["game"], pkg)
    assert any("review_rejected:misattribution" in err for err in errs_misattr)

    # 2. 提前剧透（即使 verdict 误写 pass，只要 issues 非空也必须拒收）
    rev_spoiler = make_valid_ready_review()
    rev_spoiler["verdict"] = "pass"
    rev_spoiler["issues"] = [
        {
            "category": "premature_disclosure",
            "claim_ids": ["c1"],
            "evidence_ids": ["e1"],
            "reason": "第一幕提前写出了上线次日才暴露的故障细节。",
        }
    ]
    errs_spoiler = validate_review_result(rev_spoiler, cand["game"], pkg)
    assert any("review_rejected:premature_disclosure" in err for err in errs_spoiler)

    # 3. 缺口复核若发现遗漏了输入片段，应拒收该缺口结论
    gap_rev_missed = {
        "verdict": "reject_gap",
        "checked_evidence_ids": ["e1", "e2"],
        "missed_evidence_ids": ["e2"],
        "reason": "e2 已给出可用的缓冲预案证据。",
    }
    errs_gap = validate_gap_review_result(gap_rev_missed, pkg)
    assert any("gap_rejected:missed_evidence" in err for err in errs_gap)
