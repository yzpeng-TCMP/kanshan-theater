"""两幕生成模块的输入校验、领域树校验与独立复核程序校验。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from generation.contracts import (
    CLAIM_KIND_INFERRED,
    CLAIM_KIND_REPORTED,
    GAP_TYPES,
    GROUNDING_EVIDENCE_KINDS,
    STATUS_ERROR,
    STATUS_INSUFFICIENT,
    STATUS_READY,
    collect_cited_evidence_ids,
    copy_evidence_item,
    iter_tree_claim_id_lists,
    normalize_reason,
)
from generation.schema import (
    validate_candidate_schema_v1,
    validate_gap_review_schema_v1,
    validate_input_schema_v1,
    validate_output_schema_v1,
    validate_review_schema_v1,
)


def _norm_text(value: str) -> str:
    return " ".join(value.split())


def _evidence_map(input_pkg: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    return {item["id"]: item for item in input_pkg.get("evidence", ())}


def _claims_has_non_summary_grounding(
    claim_ids: Iterable[str],
    claims_by_id: Mapping[str, Mapping[str, Any]],
    evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> Tuple[bool, bool]:
    """返回 (是否存在 reported/inferred 主张, 是否至少引用一条非纯摘要的可回查材料)。"""
    has_evidenced_claim = False
    has_strong_grounding = False
    for cid in claim_ids:
        claim = claims_by_id.get(cid)
        if not claim:
            continue
        if claim["kind"] not in (CLAIM_KIND_REPORTED, CLAIM_KIND_INFERRED):
            continue
        has_evidenced_claim = True
        for eid in claim.get("evidence_ids", ()):
            ev = evidence_by_id.get(eid)
            if ev and ev["kind"] in GROUNDING_EVIDENCE_KINDS:
                has_strong_grounding = True
                break
    return has_evidenced_claim, has_strong_grounding


def validate_input_package(payload: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """校验并规范化上游输入包；返回 (规范化副本, 错误列表)。"""
    schema_errors = validate_input_schema_v1(payload)
    if schema_errors:
        return None, schema_errors

    errors: List[str] = []
    stances = payload["question"]["stances"]
    stance_ids = [item["id"] for item in stances]
    if len(set(stance_ids)) != len(stance_ids):
        errors.append("duplicate_stance_id: question.stances[].id must be unique")

    vote_stance_id = payload["vote"]["stance_id"]
    if vote_stance_id not in stance_ids:
        errors.append(
            f"unknown_stance_id: vote.stance_id={vote_stance_id!r} not in question.stances"
        )

    seen_evidence_ids: Set[str] = set()
    for ev in payload["evidence"]:
        eid = ev["id"]
        if eid in seen_evidence_ids:
            errors.append(f"duplicate_evidence_id: duplicate evidence id {eid!r}")
        seen_evidence_ids.add(eid)

    try:
        normalized_reason = normalize_reason(payload["vote"].get("reason"))
    except TypeError as exc:
        errors.append(f"invalid_reason: {exc}")
        normalized_reason = None

    if errors:
        return None, errors

    normalized = deepcopy(dict(payload))
    normalized["vote"]["reason"] = normalized_reason
    return normalized, []


def validate_ready_domain(
    game: Mapping[str, Any],
    input_pkg: Mapping[str, Any],
    sources: Optional[Sequence[Mapping[str, Any]]] = None,
) -> List[str]:
    """校验 ready 状态剧本树的目标立场、四路径可达性、指针承接、引用闭合与来源一致性。"""
    errors: List[str] = []
    evidence_by_id = _evidence_map(input_pkg)

    stances = input_pkg["question"]["stances"]
    vote_stance_id = input_pkg["vote"]["stance_id"]
    opposite_ids = [item["id"] for item in stances if item["id"] != vote_stance_id]
    if len(opposite_ids) != 1:
        errors.append("invalid_input_stances: expected exactly one opposite stance")
    else:
        target_id = game["role"]["target_stance_id"]
        if target_id != opposite_ids[0]:
            errors.append(
                f"target_stance_mismatch: expected {opposite_ids[0]!r}, got {target_id!r}"
            )

    claims_by_id: Dict[str, Mapping[str, Any]] = {}
    for claim in game["claims"]:
        cid = claim["id"]
        if cid in claims_by_id:
            errors.append(f"duplicate_claim_id: duplicate claim id {cid!r}")
            continue
        claims_by_id[cid] = claim

        kind = claim["kind"]
        ev_ids = claim.get("evidence_ids", ())
        for eid in ev_ids:
            if eid not in evidence_by_id:
                errors.append(
                    f"fabricated_evidence_id: claim {cid!r} references unknown evidence {eid!r}"
                )
        if kind in (CLAIM_KIND_REPORTED, CLAIM_KIND_INFERRED) and not ev_ids:
            errors.append(
                f"missing_evidence_for_claim: {kind} claim {cid!r} requires evidence_ids"
            )
        if kind == CLAIM_KIND_INFERRED:
            basis = claim.get("basis")
            if not isinstance(basis, str) or not basis.strip():
                errors.append(
                    f"missing_inference_basis: inferred claim {cid!r} requires basis"
                )
        if kind == CLAIM_KIND_REPORTED:
            accounts = {
                (evidence_by_id[eid]["account_id"], evidence_by_id[eid]["attribution"])
                for eid in ev_ids
                if eid in evidence_by_id
            }
            if len(accounts) > 1:
                errors.append(
                    f"reported_multi_household: reported claim {cid!r} mixes multiple narrators"
                )

    act1 = game["act1"]
    node_ids: List[str] = [act1["id"]]
    option_ids: List[str] = []
    change_ids: List[str] = []
    ending_ids: List[str] = []

    act1_options = act1["options"]
    all_change_ids = {opt["change"]["id"] for opt in act1_options}

    if len(act1_options) != 2:
        errors.append(f"invalid_act1_options_count: expected 2, got {len(act1_options)}")

    for opt1 in act1_options:
        option_ids.append(opt1["id"])
        change = opt1["change"]
        change_ids.append(change["id"])
        act2 = opt1["act2"]
        node_ids.append(act2["id"])

        uses_id = act2["uses_change_id"]
        if uses_id != change["id"]:
            tag = (
                "cross_branch_uses_change_id"
                if uses_id in all_change_ids
                else "invalid_uses_change_id"
            )
            errors.append(
                f"{tag}: act2 {act2['id']!r} uses_change_id={uses_id!r}, expected {change['id']!r}"
            )

        act2_options = act2["options"]
        if len(act2_options) != 2:
            errors.append(
                f"invalid_act2_options_count: act2 {act2['id']!r} expected 2, got {len(act2_options)}"
            )
        for opt2 in act2_options:
            option_ids.append(opt2["id"])
            ending_ids.append(opt2["ending"]["id"])

        if len(act2_options) == 2:
            if _norm_text(act2_options[0]["label"]) == _norm_text(act2_options[1]["label"]):
                errors.append(
                    f"duplicate_act2_option_label: act2 {act2['id']!r} has identical option labels"
                )
            if _norm_text(act2_options[0]["ending"]["result"]) == _norm_text(
                act2_options[1]["ending"]["result"]
            ):
                errors.append(
                    f"identical_act2_ending: act2 {act2['id']!r} has identical ending results"
                )

    if len(set(node_ids)) != len(node_ids):
        errors.append("duplicate_node_id: act1 and act2 node ids must be unique")
    if len(set(option_ids)) != len(option_ids):
        errors.append("duplicate_option_id: option ids across the game must be unique")
    if len(set(change_ids)) != len(change_ids):
        errors.append("duplicate_change_id: change ids must be unique")
    if len(set(ending_ids)) != len(ending_ids) or len(ending_ids) != 4:
        errors.append("invalid_endings: expected 4 unique reachable endings")

    if len(act1_options) == 2:
        if _norm_text(act1_options[0]["label"]) == _norm_text(act1_options[1]["label"]):
            errors.append("duplicate_act1_option_label: act1 options have identical labels")
        if _norm_text(act1_options[0]["change"]["description"]) == _norm_text(
            act1_options[1]["change"]["description"]
        ):
            errors.append("identical_act1_change: both act1 options produce identical change")
        if _norm_text(act1_options[0]["act2"]["constraint"]) == _norm_text(
            act1_options[1]["act2"]["constraint"]
        ):
            errors.append("identical_act2_constraint: both act2 branches have identical constraint")

    for node_label, claim_ids in iter_tree_claim_id_lists(game):
        if not claim_ids:
            errors.append(f"empty_claim_ids: {node_label} must reference at least one claim")
            continue
        missing_cids = [cid for cid in claim_ids if cid not in claims_by_id]
        if missing_cids:
            errors.append(
                f"fabricated_claim_id: {node_label} references unknown claim(s) {missing_cids}"
            )
            continue
        has_evidenced, has_strong = _claims_has_non_summary_grounding(
            claim_ids, claims_by_id, evidence_by_id
        )
        if not has_evidenced:
            errors.append(
                f"setting_only_grounding: {node_label} relies solely on setting claims"
            )
        elif not has_strong:
            errors.append(
                f"summary_only_grounding: {node_label} lacks original_excerpt or checked_paraphrase evidence"
            )

    cited_eids = collect_cited_evidence_ids(game)
    distinct_accounts = {
        evidence_by_id[eid]["account_id"] for eid in cited_eids if eid in evidence_by_id
    }
    distinct_narrators = {
        (evidence_by_id[eid]["account_id"], evidence_by_id[eid]["attribution"])
        for eid in cited_eids
        if eid in evidence_by_id
    }
    if (len(distinct_accounts) > 1 or len(distinct_narrators) > 1) and not game["role"][
        "is_composite"
    ]:
        errors.append(
            "composite_flag_mismatch: cited evidence spans multiple households/narrators but role.is_composite is false"
        )

    if sources is not None:
        expected_ids = set(cited_eids)
        seen_src_ids: Set[str] = set()
        for src in sources:
            sid = src["id"]
            if sid in seen_src_ids:
                errors.append(f"duplicate_source_id: duplicate source {sid!r}")
                continue
            seen_src_ids.add(sid)
            if sid not in evidence_by_id:
                errors.append(f"fabricated_source_id: source {sid!r} not in input evidence")
                continue
            expected_item = copy_evidence_item(evidence_by_id[sid])
            actual_item = copy_evidence_item(src)
            if actual_item != expected_item:
                errors.append(
                    f"source_tampered: source {sid!r} does not match input snapshot"
                )
        if seen_src_ids != expected_ids:
            errors.append(
                f"sources_mismatch: sources={sorted(seen_src_ids)} != cited={sorted(expected_ids)}"
            )

    return errors


def validate_insufficient_domain(
    candidate: Mapping[str, Any],
    input_pkg: Mapping[str, Any],
) -> List[str]:
    """校验 insufficient_material 响应中的支撑项、缺口类型与可回查片段编号。"""
    errors: List[str] = []
    evidence_by_id = _evidence_map(input_pkg)

    gaps = candidate["gaps"]
    if not gaps:
        errors.append("empty_gaps: insufficient_material requires at least one gap")
    for idx, gap in enumerate(gaps):
        if gap["type"] not in GAP_TYPES:
            errors.append(f"invalid_gap_type: gaps[{idx}].type={gap['type']!r}")

    supported_eids: Set[str] = set()
    for idx, item in enumerate(candidate["supported"]):
        for eid in item["evidence_ids"]:
            if eid not in evidence_by_id:
                errors.append(
                    f"fabricated_evidence_id: supported[{idx}] references unknown evidence {eid!r}"
                )
            else:
                supported_eids.add(eid)

    source_ids = candidate["source_ids"]
    seen_sources: Set[str] = set()
    for eid in source_ids:
        if eid in seen_sources:
            errors.append(f"duplicate_source_id: duplicate source_id {eid!r}")
        seen_sources.add(eid)
        if eid not in evidence_by_id:
            errors.append(
                f"fabricated_evidence_id: source_ids references unknown evidence {eid!r}"
            )

    missing_from_sources = supported_eids - seen_sources
    if missing_from_sources:
        errors.append(
            f"unclosed_source_ids: supported evidence {sorted(missing_from_sources)} missing from source_ids"
        )

    if evidence_by_id and not source_ids:
        errors.append(
            "missing_recoverable_source_ids: non-empty evidence package must retain inspectable source_ids"
        )
    if not evidence_by_id and (candidate["supported"] or source_ids):
        errors.append(
            "unexpected_evidence_citation: empty evidence package cannot cite supported or source_ids"
        )

    return errors


def validate_candidate_result(
    candidate: Mapping[str, Any],
    input_pkg: Mapping[str, Any],
) -> List[str]:
    """校验第一步模型输出（Schema + 对应终态领域规则）。"""
    schema_errors = validate_candidate_schema_v1(candidate)
    if schema_errors:
        return schema_errors
    status = candidate["status"]
    if status == STATUS_READY:
        return validate_ready_domain(candidate["game"], input_pkg, sources=None)
    if status == STATUS_INSUFFICIENT:
        return validate_insufficient_domain(candidate, input_pkg)
    return [f"invalid_candidate_status: unexpected status {status!r}"]


def validate_output_contract(
    response: Mapping[str, Any],
    input_pkg: Optional[Mapping[str, Any]] = None,
) -> List[str]:
    """校验 Version 1 对外输出响应，若提供输入快照则同时执行完整领域校验。"""
    schema_errors = validate_output_schema_v1(response)
    if schema_errors:
        return schema_errors
    if input_pkg is None:
        return []

    errors: List[str] = []
    if response["request_id"] != input_pkg["request_id"]:
        errors.append("request_id_mismatch: response.request_id != input.request_id")
    if response["material_version"] != input_pkg["material_version"]:
        errors.append(
            "material_version_mismatch: response.material_version != input.material_version"
        )

    status = response["status"]
    if status == STATUS_READY:
        errors.extend(
            validate_ready_domain(
                response["game"], input_pkg, sources=response["sources"]
            )
        )
    elif status == STATUS_INSUFFICIENT:
        errors.extend(validate_insufficient_domain(response, input_pkg))
    elif status == STATUS_ERROR:
        pass
    return errors


def validate_review_result(
    review: Mapping[str, Any],
    game: Mapping[str, Any],
    input_pkg: Mapping[str, Any],
) -> List[str]:
    """程序复查第二步独立复核对 ready 候选树的引用与结论。"""
    schema_errors = validate_review_schema_v1(review)
    if schema_errors:
        return schema_errors

    errors: List[str] = []
    claims_by_id = {claim["id"]: claim for claim in game["claims"]}
    evidence_by_id = _evidence_map(input_pkg)

    persp = review["perspective_support"]
    persp_cids = persp["claim_ids"]
    persp_eids = persp["evidence_ids"]
    errors.extend(
        _verify_review_citations(
            label="perspective_support",
            claim_ids=persp_cids,
            evidence_ids=persp_eids,
            allowed_node_claim_ids=set(game["role"]["claim_ids"]),
            claims_by_id=claims_by_id,
            evidence_by_id=evidence_by_id,
        )
    )

    branch_map = {
        opt1["id"]: opt1 for opt1 in game["act1"]["options"]
    }
    seen_branches: Set[str] = set()
    for effect in review["branch_effects"]:
        opt1_id = effect["act1_option_id"]
        if opt1_id in seen_branches:
            errors.append(f"duplicate_branch_review: duplicate act1_option_id {opt1_id!r}")
            continue
        seen_branches.add(opt1_id)
        opt1 = branch_map.get(opt1_id)
        if not opt1:
            errors.append(
                f"unknown_branch_review: unknown act1_option_id {opt1_id!r}"
            )
            continue
        if effect["act2_id"] != opt1["act2"]["id"]:
            errors.append(
                f"branch_act2_mismatch: expected {opt1['act2']['id']!r}, got {effect['act2_id']!r}"
            )
        if effect["uses_change_id"] != opt1["change"]["id"]:
            errors.append(
                f"branch_change_mismatch: expected {opt1['change']['id']!r}, got {effect['uses_change_id']!r}"
            )
        if not effect["is_substantive"]:
            errors.append(
                f"non_substantive_branch: branch {opt1_id!r} lacks substantive act2 difference"
            )
        allowed_cids = set(opt1["change"]["claim_ids"]) | set(opt1["act2"]["claim_ids"])
        errors.extend(
            _verify_review_citations(
                label=f"branch_effects:{opt1_id}",
                claim_ids=effect["claim_ids"],
                evidence_ids=effect["evidence_ids"],
                allowed_node_claim_ids=allowed_cids,
                claims_by_id=claims_by_id,
                evidence_by_id=evidence_by_id,
            )
        )

    if seen_branches != set(branch_map.keys()):
        errors.append(
            f"missing_branch_review: reviewed={sorted(seen_branches)}, expected={sorted(branch_map.keys())}"
        )

    for idx, issue in enumerate(review["issues"]):
        for cid in issue["claim_ids"]:
            if cid not in claims_by_id:
                errors.append(
                    f"fabricated_review_claim_id: issues[{idx}] references unknown claim {cid!r}"
                )
        for eid in issue["evidence_ids"]:
            if eid not in evidence_by_id:
                errors.append(
                    f"fabricated_review_evidence_id: issues[{idx}] references unknown evidence {eid!r}"
                )
        errors.append(f"review_rejected:{issue['category']}: {issue['reason']}")

    if review["verdict"] != "pass" and not review["issues"]:
        errors.append("review_rejected:verdict_not_pass")

    return errors


def _verify_review_citations(
    *,
    label: str,
    claim_ids: Sequence[str],
    evidence_ids: Sequence[str],
    allowed_node_claim_ids: Set[str],
    claims_by_id: Mapping[str, Mapping[str, Any]],
    evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> List[str]:
    errors: List[str] = []
    for cid in claim_ids:
        if cid not in claims_by_id:
            errors.append(f"fabricated_review_claim_id: {label} unknown claim {cid!r}")
    for eid in evidence_ids:
        if eid not in evidence_by_id:
            errors.append(f"fabricated_review_evidence_id: {label} unknown evidence {eid!r}")
    if errors:
        return errors

    if not any(cid in allowed_node_claim_ids for cid in claim_ids):
        errors.append(
            f"unlinked_review_claim: {label} claim_ids {list(claim_ids)} do not link to target node"
        )

    linked_eids = {
        eid
        for cid in claim_ids
        for eid in claims_by_id[cid].get("evidence_ids", ())
    }
    if not any(eid in linked_eids for eid in evidence_ids):
        errors.append(
            f"unlinked_review_evidence: {label} evidence_ids {list(evidence_ids)} not linked to cited claims"
        )

    has_evidenced, has_strong = _claims_has_non_summary_grounding(
        claim_ids, claims_by_id, evidence_by_id
    )
    if not has_evidenced:
        errors.append(
            f"review_setting_only: {label} relies solely on setting claims"
        )
    elif not has_strong:
        errors.append(
            f"review_summary_only: {label} lacks original_excerpt or checked_paraphrase support"
        )
    return errors


def validate_gap_review_result(
    review: Mapping[str, Any],
    input_pkg: Mapping[str, Any],
) -> List[str]:
    """程序复查第二步独立复核对缺口结论的核验结果。"""
    schema_errors = validate_gap_review_schema_v1(review)
    if schema_errors:
        return schema_errors

    errors: List[str] = []
    evidence_by_id = _evidence_map(input_pkg)

    for eid in review["checked_evidence_ids"]:
        if eid not in evidence_by_id:
            errors.append(f"fabricated_review_evidence_id: unknown checked id {eid!r}")
    for eid in review["missed_evidence_ids"]:
        if eid not in evidence_by_id:
            errors.append(f"fabricated_review_evidence_id: unknown missed id {eid!r}")

    if evidence_by_id and not review["checked_evidence_ids"]:
        errors.append("gap_review_did_not_check_evidence")

    if review["missed_evidence_ids"]:
        errors.append(
            f"gap_rejected:missed_evidence:{review['missed_evidence_ids']}: {review['reason']}"
        )
    elif review["verdict"] != "confirm_gap":
        errors.append(f"gap_rejected:{review['reason']}")

    return errors
