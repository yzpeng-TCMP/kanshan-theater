"""Version 1 JSON Schema、严格 JSON 解析与提示词约束的离线测试。"""

from __future__ import annotations

import json
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from generation.contracts import parse_strict_json
from generation.prompts import (
    GENERATION_SYSTEM_PROMPT,
    REVIEW_GAP_SYSTEM_PROMPT,
    REVIEW_READY_SYSTEM_PROMPT,
    build_gap_review_messages,
    build_generation_messages,
    build_ready_review_messages,
)
from generation.schema import (
    load_schema_v1,
    validate_candidate_schema_v1,
    validate_output_schema_v1,
)
from tests.generation_fixtures import (
    make_assembled_ready_response,
    make_gap_example_01_response,
    make_valid_input,
    make_valid_ready_candidate,
)


def test_schema_v1_is_valid_draft_2020_12():
    schema = load_schema_v1()
    Draft202012Validator.check_schema(schema)


def test_valid_outputs_pass_schema_v1():
    ready = make_assembled_ready_response()
    assert validate_output_schema_v1(ready) == []

    gap = make_gap_example_01_response()
    assert validate_output_schema_v1(gap) == []

    err = {
        "schema_version": 1,
        "request_id": "req-1",
        "material_version": "v1",
        "status": "error",
        "error": {"code": "timeout", "retryable": True, "message": "请求超时"},
    }
    assert validate_output_schema_v1(err) == []


def test_schema_v1_rejects_structural_violations():
    # 1. 第一幕选项不是 2 个
    bad_options = make_assembled_ready_response()
    bad_options["game"]["act1"]["options"].pop()
    assert validate_output_schema_v1(bad_options)

    # 2. inferred 主张缺少 basis
    bad_claim = make_valid_ready_candidate()
    bad_claim["game"]["claims"][2]["basis"] = ""
    assert validate_candidate_schema_v1(bad_claim)

    # 3. reported 主张没有 evidence_ids
    bad_reported = make_valid_ready_candidate()
    bad_reported["game"]["claims"][0]["evidence_ids"] = []
    assert validate_candidate_schema_v1(bad_reported)

    # 4. extra unknown field
    extra_field = make_assembled_ready_response()
    extra_field["unexpected"] = True
    assert validate_output_schema_v1(extra_field)

    # 5. 非法 error.code
    bad_err = {
        "schema_version": 1,
        "request_id": "req-1",
        "material_version": "v1",
        "status": "error",
        "error": {"code": "unknown_code", "retryable": False, "message": "x"},
    }
    assert validate_output_schema_v1(bad_err)


@pytest.mark.parametrize("points", [[], ["一句"], [""] * 2, ["你正在筹款。"] * 2, ["一", "二", "三", "四"]])
def test_schema_v1_rejects_invalid_act1_situation_points(points):
    ready = make_assembled_ready_response()
    ready["game"]["act1"]["situation"] = points
    assert validate_output_schema_v1(ready)


def test_parse_strict_json_rejects_bad_truncated_and_duplicate_keys():
    assert parse_strict_json('{"ok": 1, "nested": {"x": "y"}}') == {
        "ok": 1,
        "nested": {"x": "y"},
    }

    with pytest.raises(ValueError):
        parse_strict_json("")
    with pytest.raises(ValueError):
        parse_strict_json('{"status": "ready", "game": ')
    with pytest.raises(ValueError):
        parse_strict_json("[1, 2, 3]")
    with pytest.raises(ValueError):
        parse_strict_json('{"status": "ready", "status": "error"}')


def test_prompts_contain_json_and_exclude_hardcoded_story_examples():
    pkg = make_valid_input()
    cand = make_valid_ready_candidate()
    gen_sys, gen_user = build_generation_messages(pkg)
    rev_sys, rev_user = build_ready_review_messages(cand["game"], pkg)
    gap_sys, gap_user = build_gap_review_messages(
        {
            "supported": [],
            "gaps": [{"type": "perspective", "detail": "缺口", "impact": "影响"}],
            "source_ids": ["e1"],
        },
        pkg,
    )

    for text in (
        GENERATION_SYSTEM_PROMPT,
        REVIEW_READY_SYSTEM_PROMPT,
        REVIEW_GAP_SYSTEM_PROMPT,
        gen_sys,
        gen_user,
        rev_sys,
        rev_user,
        gap_sys,
        gap_user,
    ):
        assert "json" in text.lower()
        assert "json" in text

    forbidden_terms = (
        "彩礼",
        "18.8",
        "8.8万",
        "58.8",
        "装修款",
        "回礼",
        "刘艺婷",
        "酒心糖三角",
        "领队",
        "社团",
    )
    for system_prompt in (
        GENERATION_SYSTEM_PROMPT,
        REVIEW_READY_SYSTEM_PROMPT,
        REVIEW_GAP_SYSTEM_PROMPT,
    ):
        for term in forbidden_terms:
            assert term not in system_prompt


def test_generation_prompt_carries_inference_guidance_and_retry_instruction():
    pkg = make_valid_input()
    _, first_user = build_generation_messages(pkg)
    first_payload = json.loads(first_user)
    assert "原则性区别" in first_payload["guidance"]
    assert "推断" in first_payload["guidance"]
    assert "retry_instruction" not in first_payload

    _, retry_user = build_generation_messages(
        pkg,
        retry_feedback=["composite_flag_mismatch: role.is_composite is false"],
    )
    retry_payload = json.loads(retry_user)
    assert retry_payload["previous_validation_errors"] == [
        "composite_flag_mismatch: role.is_composite is false"
    ]
    assert "is_composite" in retry_payload["retry_instruction"]
    assert "insufficient_material" in retry_payload["retry_instruction"]
