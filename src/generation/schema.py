"""Version 1 JSON Schema 加载与校验工具。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping

from jsonschema import Draft202012Validator, ValidationError

from generation.contracts import ISSUE_CATEGORIES, STATUS_ERROR, STATUS_INSUFFICIENT, STATUS_READY

_SCHEMA_PATH = Path(__file__).with_name("schema_v1.json")


@lru_cache(maxsize=1)
def load_schema_v1() -> Dict[str, Any]:
    """读取 Version 1 对外输出契约的 JSON Schema。"""
    with _SCHEMA_PATH.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _shared_defs() -> Dict[str, Any]:
    return load_schema_v1()["$defs"]


@lru_cache(maxsize=1)
def build_input_schema_v1() -> Dict[str, Any]:
    """构造输入材料与首票契约的 JSON Schema。"""
    defs = _shared_defs()
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": defs,
        "type": "object",
        "additionalProperties": True,
        "required": ["request_id", "material_version", "question", "vote", "evidence"],
        "properties": {
            "request_id": defs["non_empty_string"],
            "material_version": defs["non_empty_string"],
            "question": {
                "type": "object",
                "additionalProperties": True,
                "required": ["url", "title", "ballot_prompt", "stances"],
                "properties": {
                    "url": defs["non_empty_string"],
                    "title": defs["non_empty_string"],
                    "ballot_prompt": defs["non_empty_string"],
                    "background": {"type": ["string", "null"]},
                    "stances": {
                        "type": "array",
                        "minItems": 2,
                        "maxItems": 2,
                        "items": {
                            "type": "object",
                            "additionalProperties": True,
                            "required": ["id", "label"],
                            "properties": {
                                "id": defs["non_empty_string"],
                                "label": defs["non_empty_string"],
                            },
                        },
                    },
                },
            },
            "vote": {
                "type": "object",
                "additionalProperties": True,
                "required": ["stance_id"],
                "properties": {
                    "stance_id": defs["non_empty_string"],
                    "reason": {"type": ["string", "null"]},
                },
            },
            "evidence": {
                "type": "array",
                "items": defs["source_item"],
            },
        },
    }


@lru_cache(maxsize=1)
def build_candidate_schema_v1() -> Dict[str, Any]:
    """构造模型第一步输出（未回填 game_id/sources）的 JSON Schema。"""
    defs = _shared_defs()
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": defs,
        "oneOf": [
            {
                "type": "object",
                "additionalProperties": False,
                "required": ["status", "game"],
                "properties": {
                    "status": {"const": STATUS_READY},
                    "game": {"$ref": "#/$defs/game"},
                },
            },
            {
                "type": "object",
                "additionalProperties": False,
                "required": ["status", "supported", "gaps", "source_ids"],
                "properties": {
                    "status": {"const": STATUS_INSUFFICIENT},
                    "supported": {
                        "type": "array",
                        "items": {"$ref": "#/$defs/supported_item"},
                    },
                    "gaps": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"$ref": "#/$defs/gap_item"},
                    },
                    "source_ids": {
                        "type": "array",
                        "uniqueItems": True,
                        "items": {"$ref": "#/$defs/non_empty_string"},
                    },
                },
            },
        ],
    }


@lru_cache(maxsize=1)
def build_review_schema_v1() -> Dict[str, Any]:
    """构造第二步独立复核（ready 候选树）的 JSON Schema。"""
    defs = _shared_defs()
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": defs,
        "type": "object",
        "additionalProperties": False,
        "required": ["verdict", "perspective_support", "branch_effects", "issues"],
        "properties": {
            "verdict": {"type": "string", "enum": ["pass", "reject"]},
            "perspective_support": {
                "type": "object",
                "additionalProperties": False,
                "required": ["claim_ids", "evidence_ids", "reason"],
                "properties": {
                    "claim_ids": {"$ref": "#/$defs/non_empty_string_array"},
                    "evidence_ids": {"$ref": "#/$defs/non_empty_string_array"},
                    "reason": {"$ref": "#/$defs/non_empty_string"},
                },
            },
            "branch_effects": {
                "type": "array",
                "minItems": 2,
                "maxItems": 2,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "act1_option_id",
                        "act2_id",
                        "uses_change_id",
                        "claim_ids",
                        "evidence_ids",
                        "substantive_difference",
                        "is_substantive",
                    ],
                    "properties": {
                        "act1_option_id": {"$ref": "#/$defs/non_empty_string"},
                        "act2_id": {"$ref": "#/$defs/non_empty_string"},
                        "uses_change_id": {"$ref": "#/$defs/non_empty_string"},
                        "claim_ids": {"$ref": "#/$defs/non_empty_string_array"},
                        "evidence_ids": {"$ref": "#/$defs/non_empty_string_array"},
                        "substantive_difference": {"$ref": "#/$defs/non_empty_string"},
                        "is_substantive": {"type": "boolean"},
                    },
                },
            },
            "issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["category", "claim_ids", "evidence_ids", "reason"],
                    "properties": {
                        "category": {"type": "string", "enum": list(ISSUE_CATEGORIES)},
                        "claim_ids": {
                            "type": "array",
                            "items": {"$ref": "#/$defs/non_empty_string"},
                        },
                        "evidence_ids": {
                            "type": "array",
                            "items": {"$ref": "#/$defs/non_empty_string"},
                        },
                        "reason": {"$ref": "#/$defs/non_empty_string"},
                    },
                },
            },
        },
    }


@lru_cache(maxsize=1)
def build_gap_review_schema_v1() -> Dict[str, Any]:
    """构造第二步独立复核（insufficient_material 缺口判断）的 JSON Schema。"""
    defs = _shared_defs()
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": defs,
        "type": "object",
        "additionalProperties": False,
        "required": ["verdict", "checked_evidence_ids", "missed_evidence_ids", "reason"],
        "properties": {
            "verdict": {"type": "string", "enum": ["confirm_gap", "reject_gap"]},
            "checked_evidence_ids": {
                "type": "array",
                "items": {"$ref": "#/$defs/non_empty_string"},
            },
            "missed_evidence_ids": {
                "type": "array",
                "items": {"$ref": "#/$defs/non_empty_string"},
            },
            "reason": {"$ref": "#/$defs/non_empty_string"},
        },
    }


def _format_error(err: ValidationError) -> str:
    path = ".".join(str(part) for part in err.absolute_path) or "<root>"
    return f"schema:{path}: {err.message}"


def _validate_with_status_branch(
    data: Any,
    schema: Mapping[str, Any],
    branch_map: Mapping[str, Mapping[str, Any]],
) -> List[str]:
    if not isinstance(data, Mapping):
        return ["schema:<root>: value must be a JSON object"]
    status = data.get("status")
    if isinstance(status, str) and status in branch_map:
        validator = Draft202012Validator(branch_map[status])
    else:
        validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda item: list(item.absolute_path))
    return [_format_error(err) for err in errors]


def validate_output_schema_v1(data: Any) -> List[str]:
    """按 Version 1 对外输出契约校验响应结构。"""
    schema = load_schema_v1()
    defs = schema["$defs"]
    branch_map = {
        STATUS_READY: {
            "$schema": schema["$schema"],
            "$defs": defs,
            "$ref": "#/$defs/ready_response",
        },
        STATUS_INSUFFICIENT: {
            "$schema": schema["$schema"],
            "$defs": defs,
            "$ref": "#/$defs/insufficient_material_response",
        },
        STATUS_ERROR: {
            "$schema": schema["$schema"],
            "$defs": defs,
            "$ref": "#/$defs/error_response",
        },
    }
    return _validate_with_status_branch(data, schema, branch_map)


def validate_candidate_schema_v1(data: Any) -> List[str]:
    """校验模型第一步返回的候选输出结构。"""
    schema = build_candidate_schema_v1()
    defs = schema["$defs"]
    branches = schema["oneOf"]
    branch_map = {
        STATUS_READY: {
            "$schema": schema["$schema"],
            "$defs": defs,
            **branches[0],
        },
        STATUS_INSUFFICIENT: {
            "$schema": schema["$schema"],
            "$defs": defs,
            **branches[1],
        },
    }
    return _validate_with_status_branch(data, schema, branch_map)


def validate_input_schema_v1(data: Any) -> List[str]:
    """校验输入材料包与首票结构。"""
    if not isinstance(data, Mapping):
        return ["schema:<root>: input payload must be a JSON object"]
    validator = Draft202012Validator(build_input_schema_v1())
    errors = sorted(validator.iter_errors(data), key=lambda item: list(item.absolute_path))
    return [_format_error(err) for err in errors]


def validate_review_schema_v1(data: Any) -> List[str]:
    """校验 ready 独立复核响应结构。"""
    if not isinstance(data, Mapping):
        return ["schema:<root>: review output must be a JSON object"]
    validator = Draft202012Validator(build_review_schema_v1())
    errors = sorted(validator.iter_errors(data), key=lambda item: list(item.absolute_path))
    return [_format_error(err) for err in errors]


def validate_gap_review_schema_v1(data: Any) -> List[str]:
    """校验 insufficient_material 独立复核响应结构。"""
    if not isinstance(data, Mapping):
        return ["schema:<root>: gap review output must be a JSON object"]
    validator = Draft202012Validator(build_gap_review_schema_v1())
    errors = sorted(validator.iter_errors(data), key=lambda item: list(item.absolute_path))
    return [_format_error(err) for err in errors]
