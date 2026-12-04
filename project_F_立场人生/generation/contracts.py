"""《立场人生》两幕生成模块的契约常量、数据结构与辅助工具。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

SCHEMA_VERSION = 1

STATUS_READY = "ready"
STATUS_INSUFFICIENT = "insufficient_material"
STATUS_ERROR = "error"
TERMINAL_STATUSES = (STATUS_READY, STATUS_INSUFFICIENT, STATUS_ERROR)

EVIDENCE_KIND_EXCERPT = "original_excerpt"
EVIDENCE_KIND_PARAPHRASE = "checked_paraphrase"
EVIDENCE_KIND_SUMMARY = "search_summary"
EVIDENCE_KINDS = (
    EVIDENCE_KIND_EXCERPT,
    EVIDENCE_KIND_PARAPHRASE,
    EVIDENCE_KIND_SUMMARY,
)
GROUNDING_EVIDENCE_KINDS = (
    EVIDENCE_KIND_EXCERPT,
    EVIDENCE_KIND_PARAPHRASE,
)

CLAIM_KIND_REPORTED = "reported"
CLAIM_KIND_INFERRED = "inferred"
CLAIM_KIND_SETTING = "setting"
CLAIM_KINDS = (
    CLAIM_KIND_REPORTED,
    CLAIM_KIND_INFERRED,
    CLAIM_KIND_SETTING,
)

GAP_TYPE_PERSPECTIVE = "perspective"
GAP_TYPE_FIRST_CHOICE = "first_choice"
GAP_TYPE_LATER_CONSTRAINT = "later_constraint"
GAP_TYPES = (
    GAP_TYPE_PERSPECTIVE,
    GAP_TYPE_FIRST_CHOICE,
    GAP_TYPE_LATER_CONSTRAINT,
)

ERROR_INVALID_INPUT = "invalid_input"
ERROR_CONFIGURATION = "configuration_error"
ERROR_TIMEOUT = "timeout"
ERROR_RATE_LIMITED = "rate_limited"
ERROR_PROVIDER_UNAVAILABLE = "provider_unavailable"
ERROR_INVALID_OUTPUT = "invalid_output"
ERROR_CODES = (
    ERROR_INVALID_INPUT,
    ERROR_CONFIGURATION,
    ERROR_TIMEOUT,
    ERROR_RATE_LIMITED,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_INVALID_OUTPUT,
)

ISSUE_CATEGORIES = (
    "misattribution",
    "premature_disclosure",
    "ungrounded_consequence",
    "household_conflict",
    "non_divergent_branches",
    "reported_vs_inferred_confusion",
    "other",
)


class ProviderCallError(Exception):
    """模型调用阶段发生的技术或契约错误。"""

    def __init__(
        self,
        *,
        code: str,
        retryable: bool,
        message: str,
        elapsed_ms: int = 0,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.message = message
        self.elapsed_ms = elapsed_ms


@dataclass(frozen=True)
class TokenUsage:
    """单次模型调用的 token 用量。"""

    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None

    def to_dict(self) -> Dict[str, Optional[int]]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
        }


@dataclass(frozen=True)
class ModelResponse:
    """一次结构化 JSON 模型调用的解析结果与耗时用量。"""

    data: Dict[str, Any]
    elapsed_ms: int
    usage: TokenUsage
    model: str
    finish_reason: Optional[str] = "stop"


@dataclass
class GenerationTelemetry:
    """脱敏后的生成与复核执行记录（不含密钥、原文或完整玩家原话）。"""

    request_id: str
    material_version: str
    evidence_ids: Tuple[str, ...]
    status: str
    model: Optional[str] = None
    attempts: int = 0
    gen_ms: int = 0
    review_ms: int = 0
    gen_usage: Optional[Dict[str, Optional[int]]] = None
    review_usage: Optional[Dict[str, Optional[int]]] = None
    validation_errors: List[str] = field(default_factory=list)
    error_code: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "material_version": self.material_version,
            "evidence_ids": list(self.evidence_ids),
            "status": self.status,
            "model": self.model,
            "attempts": self.attempts,
            "gen_ms": self.gen_ms,
            "review_ms": self.review_ms,
            "gen_usage": self.gen_usage,
            "review_usage": self.review_usage,
            "validation_errors": list(self.validation_errors),
            "error_code": self.error_code,
        }


@dataclass(frozen=True)
class GenerationReport:
    """对外契约响应与脱敏遥测信息的组合返回。"""

    response: Dict[str, Any]
    telemetry: GenerationTelemetry


def _unique_object_pairs_hook(pairs: Sequence[Tuple[str, Any]]) -> Dict[str, Any]:
    obj: Dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def parse_strict_json(raw_text: Any) -> Dict[str, Any]:
    """严格解析单个 JSON 对象，拒绝空内容、语法错误、非对象根与重复键。"""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("empty JSON payload")
    parsed = json.loads(raw_text, object_pairs_hook=_unique_object_pairs_hook)
    if not isinstance(parsed, dict):
        raise ValueError("JSON root must be an object")
    return parsed


def normalize_reason(reason: Any) -> Optional[str]:
    """规范化玩家首票理由：缺省、空串或纯空白均返回 None。"""
    if reason is None:
        return None
    if not isinstance(reason, str):
        raise TypeError("vote.reason must be a string or null")
    stripped = reason.strip()
    return stripped if stripped else None


def copy_evidence_item(item: Mapping[str, Any]) -> Dict[str, Any]:
    """从输入快照复制单条片段，保留原始字段。"""
    copied: Dict[str, Any] = {
        "id": item["id"],
        "url": item["url"],
        "attribution": item["attribution"],
        "account_id": item["account_id"],
        "text": item["text"],
        "kind": item["kind"],
    }
    if item.get("time_note") is not None:
        copied["time_note"] = item["time_note"]
    if item.get("limits") is not None:
        copied["limits"] = item["limits"]
    return copied


def iter_tree_claim_id_lists(game: Mapping[str, Any]) -> List[Tuple[str, Sequence[str]]]:
    """按固定遍历顺序返回树上所有挂接 claim_ids 的节点名与编号列表。"""
    nodes: List[Tuple[str, Sequence[str]]] = [
        ("role", game["role"]["claim_ids"]),
        ("act1", game["act1"]["claim_ids"]),
    ]
    for opt1 in game["act1"]["options"]:
        opt1_id = opt1["id"]
        nodes.append((f"change:{opt1['change']['id']}", opt1["change"]["claim_ids"]))
        act2 = opt1["act2"]
        nodes.append((f"act2:{act2['id']}", act2["claim_ids"]))
        for opt2 in act2["options"]:
            nodes.append(
                (f"ending:{opt1_id}:{opt2['ending']['id']}", opt2["ending"]["claim_ids"])
            )
    return nodes


def collect_active_claim_ids(game: Mapping[str, Any]) -> List[str]:
    """按出现顺序去重收集树上所有被引用的 claim_id。"""
    seen = set()
    ordered: List[str] = []
    for _, claim_ids in iter_tree_claim_id_lists(game):
        for cid in claim_ids:
            if cid not in seen:
                seen.add(cid)
                ordered.append(cid)
    return ordered


def collect_cited_evidence_ids(game: Mapping[str, Any]) -> List[str]:
    """收集树上所有实际引用到的输入片段编号，按出现顺序去重。"""
    claims_by_id = {claim["id"]: claim for claim in game["claims"]}
    seen = set()
    ordered: List[str] = []
    for cid in collect_active_claim_ids(game):
        claim = claims_by_id.get(cid)
        if not claim:
            continue
        for eid in claim.get("evidence_ids", ()):
            if eid not in seen:
                seen.add(eid)
                ordered.append(eid)
    return ordered


def build_sources_index(
    game: Mapping[str, Any],
    evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """根据输入快照组装本局实际引用的 sources[] 列表。"""
    sources: List[Dict[str, Any]] = []
    for eid in collect_cited_evidence_ids(game):
        if eid in evidence_by_id:
            sources.append(copy_evidence_item(evidence_by_id[eid]))
    return sources


def make_ready_response(
    *,
    request_id: str,
    material_version: str,
    game_id: str,
    game: Dict[str, Any],
    sources: List[Dict[str, Any]],
) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "material_version": material_version,
        "status": STATUS_READY,
        "game_id": game_id,
        "game": game,
        "sources": sources,
    }


def make_insufficient_response(
    *,
    request_id: str,
    material_version: str,
    supported: List[Dict[str, Any]],
    gaps: List[Dict[str, Any]],
    source_ids: List[str],
) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "material_version": material_version,
        "status": STATUS_INSUFFICIENT,
        "supported": supported,
        "gaps": gaps,
        "source_ids": source_ids,
    }


def make_error_response(
    *,
    request_id: str,
    material_version: str,
    code: str,
    retryable: bool,
    message: str,
) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "material_version": material_version,
        "status": STATUS_ERROR,
        "error": {
            "code": code,
            "retryable": retryable,
            "message": message,
        },
    }
