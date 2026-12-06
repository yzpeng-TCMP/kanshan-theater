"""两幕生成与独立复核编排流水线。"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Mapping, Optional
from uuid import uuid4

from generation.client import DeepSeekClient, ModelClient
from generation.contracts import (
    ERROR_INVALID_INPUT,
    ERROR_INVALID_OUTPUT,
    STATUS_ERROR,
    STATUS_INSUFFICIENT,
    STATUS_READY,
    GenerationReport,
    GenerationTelemetry,
    ProviderCallError,
    build_sources_index,
    make_error_response,
    make_insufficient_response,
    make_ready_response,
)
from generation.prompts import (
    build_gap_review_messages,
    build_generation_messages,
    build_ready_review_messages,
)
from generation.validators import (
    validate_candidate_result,
    validate_gap_review_result,
    validate_input_package,
    validate_output_contract,
    validate_review_result,
)

logger = logging.getLogger(__name__)


def _safe_str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _merge_usage(
    prev: Optional[Dict[str, Optional[int]]],
    curr: Dict[str, Optional[int]],
) -> Dict[str, Optional[int]]:
    if prev is None:
        return dict(curr)
    merged: Dict[str, Optional[int]] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        a = prev.get(key)
        b = curr.get(key)
        if a is None and b is None:
            merged[key] = None
        else:
            merged[key] = (a or 0) + (b or 0)
    return merged


def _log_telemetry(telemetry: GenerationTelemetry) -> None:
    """只记录脱敏字段，不输出密钥、完整玩家原话和原文片段正文。"""
    logger.info(
        "generation_finished request_id=%s material_version=%s status=%s model=%s "
        "evidence_ids=%s attempts=%s gen_ms=%s review_ms=%s error_code=%s "
        "gen_usage=%s review_usage=%s validation_errors=%s",
        telemetry.request_id,
        telemetry.material_version,
        telemetry.status,
        telemetry.model,
        list(telemetry.evidence_ids),
        telemetry.attempts,
        telemetry.gen_ms,
        telemetry.review_ms,
        telemetry.error_code,
        telemetry.gen_usage,
        telemetry.review_usage,
        telemetry.validation_errors,
    )


def _empty_evidence_response(input_pkg: Mapping[str, Any]) -> Dict[str, Any]:
    stances = input_pkg["question"]["stances"]
    vote_stance_id = input_pkg["vote"]["stance_id"]
    target_stance = next(s for s in stances if s["id"] != vote_stance_id)
    question_url = input_pkg["question"]["url"]
    gaps = [
        {
            "type": "perspective",
            "detail": (
                f"当前材料包为空，缺少支撑「{target_stance['label']}」立场的当事人依据。"
                f"原问题入口：{question_url}"
            ),
            "impact": "没有可回查的当事人片段，无法据此编排角色顾虑、第一幕取舍与第二幕约束。",
        }
    ]
    return make_insufficient_response(
        request_id=input_pkg["request_id"],
        material_version=input_pkg["material_version"],
        supported=[],
        gaps=gaps,
        source_ids=[],
    )


def generate_with_report(
    payload: Any,
    *,
    client: Optional[ModelClient] = None,
    max_invalid_output_retries: int = 1,
    game_id_factory: Optional[Callable[[], str]] = None,
) -> GenerationReport:
    """执行输入校验、生成、独立复核与终态装配，返回契约响应及脱敏遥测。"""
    raw_request_id = _safe_str(payload.get("request_id")) if isinstance(payload, Mapping) else ""
    raw_material_ver = (
        _safe_str(payload.get("material_version")) if isinstance(payload, Mapping) else ""
    )

    normalized, input_errors = validate_input_package(payload)
    if input_errors or normalized is None:
        response = make_error_response(
            request_id=raw_request_id,
            material_version=raw_material_ver,
            code=ERROR_INVALID_INPUT,
            retryable=False,
            message=f"输入校验失败：{'; '.join(input_errors[:3])}",
        )
        telemetry = GenerationTelemetry(
            request_id=raw_request_id,
            material_version=raw_material_ver,
            evidence_ids=(),
            status=STATUS_ERROR,
            validation_errors=input_errors,
            error_code=ERROR_INVALID_INPUT,
        )
        _log_telemetry(telemetry)
        return GenerationReport(response=response, telemetry=telemetry)

    request_id = normalized["request_id"]
    material_version = normalized["material_version"]
    evidence_ids = tuple(item["id"] for item in normalized["evidence"])
    evidence_by_id = {item["id"]: item for item in normalized["evidence"]}

    if not evidence_ids:
        response = _empty_evidence_response(normalized)
        contract_errors = validate_output_contract(response, normalized)
        if contract_errors:
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=ERROR_INVALID_OUTPUT,
                retryable=False,
                message=f"空材料缺口装配校验失败：{'; '.join(contract_errors)}",
            )
            telemetry = GenerationTelemetry(
                request_id=request_id,
                material_version=material_version,
                evidence_ids=evidence_ids,
                status=STATUS_ERROR,
                validation_errors=contract_errors,
                error_code=ERROR_INVALID_OUTPUT,
            )
        else:
            telemetry = GenerationTelemetry(
                request_id=request_id,
                material_version=material_version,
                evidence_ids=evidence_ids,
                status=STATUS_INSUFFICIENT,
            )
        _log_telemetry(telemetry)
        return GenerationReport(response=response, telemetry=telemetry)

    if client is None:
        try:
            client = DeepSeekClient.from_env()
        except ProviderCallError as exc:
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=exc.code,
                retryable=exc.retryable,
                message=exc.message,
            )
            telemetry = GenerationTelemetry(
                request_id=request_id,
                material_version=material_version,
                evidence_ids=evidence_ids,
                status=STATUS_ERROR,
                error_code=exc.code,
                validation_errors=[exc.message],
            )
            _log_telemetry(telemetry)
            return GenerationReport(response=response, telemetry=telemetry)

    telemetry = GenerationTelemetry(
        request_id=request_id,
        material_version=material_version,
        evidence_ids=evidence_ids,
        status=STATUS_ERROR,
        model=client.model_name,
    )

    retry_feedback: Optional[List[str]] = None
    max_attempts = max(1, 1 + max_invalid_output_retries)

    for attempt in range(1, max_attempts + 1):
        telemetry.attempts = attempt
        gen_sys, gen_user = build_generation_messages(
            normalized, retry_feedback=retry_feedback
        )
        try:
            gen_res = client.complete_json(
                system_prompt=gen_sys,
                user_prompt=gen_user,
                temperature=0.2,
            )
        except ProviderCallError as exc:
            telemetry.gen_ms += exc.elapsed_ms
            if exc.code == ERROR_INVALID_OUTPUT and attempt < max_attempts:
                telemetry.validation_errors.append(exc.message)
                retry_feedback = [exc.message]
                continue
            telemetry.error_code = exc.code
            telemetry.validation_errors.append(exc.message)
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=exc.code,
                retryable=exc.retryable,
                message=exc.message,
            )
            _log_telemetry(telemetry)
            return GenerationReport(response=response, telemetry=telemetry)

        telemetry.model = gen_res.model
        telemetry.gen_ms += gen_res.elapsed_ms
        telemetry.gen_usage = _merge_usage(telemetry.gen_usage, gen_res.usage.to_dict())

        candidate = gen_res.data
        cand_errors = validate_candidate_result(candidate, normalized)
        if cand_errors:
            telemetry.validation_errors.extend(cand_errors)
            if attempt < max_attempts:
                retry_feedback = cand_errors
                continue
            telemetry.error_code = ERROR_INVALID_OUTPUT
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=ERROR_INVALID_OUTPUT,
                retryable=True,
                message=f"生成输出未通过结构或领域校验：{'; '.join(cand_errors[:3])}",
            )
            _log_telemetry(telemetry)
            return GenerationReport(response=response, telemetry=telemetry)

        cand_status = candidate["status"]
        if cand_status == STATUS_READY:
            rev_sys, rev_user = build_ready_review_messages(candidate["game"], normalized)
        else:
            rev_sys, rev_user = build_gap_review_messages(candidate, normalized)

        try:
            rev_res = client.complete_json(
                system_prompt=rev_sys,
                user_prompt=rev_user,
                temperature=0.0,
            )
        except ProviderCallError as exc:
            telemetry.review_ms += exc.elapsed_ms
            if exc.code == ERROR_INVALID_OUTPUT and attempt < max_attempts:
                telemetry.validation_errors.append(f"review:{exc.message}")
                retry_feedback = [f"独立复核格式异常：{exc.message}"]
                continue
            telemetry.error_code = exc.code
            telemetry.validation_errors.append(exc.message)
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=exc.code,
                retryable=exc.retryable,
                message=exc.message,
            )
            _log_telemetry(telemetry)
            return GenerationReport(response=response, telemetry=telemetry)

        telemetry.review_ms += rev_res.elapsed_ms
        telemetry.review_usage = _merge_usage(telemetry.review_usage, rev_res.usage.to_dict())

        if cand_status == STATUS_READY:
            rev_errors = validate_review_result(rev_res.data, candidate["game"], normalized)
        else:
            rev_errors = validate_gap_review_result(rev_res.data, normalized)

        if rev_errors:
            telemetry.validation_errors.extend(rev_errors)
            if attempt < max_attempts:
                retry_feedback = rev_errors
                continue
            telemetry.error_code = ERROR_INVALID_OUTPUT
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=ERROR_INVALID_OUTPUT,
                retryable=True,
                message=f"独立复核未通过：{'; '.join(rev_errors[:3])}",
            )
            _log_telemetry(telemetry)
            return GenerationReport(response=response, telemetry=telemetry)

        if cand_status == STATUS_READY:
            game_id = game_id_factory() if game_id_factory else f"game_{uuid4().hex[:12]}"
            sources = build_sources_index(candidate["game"], evidence_by_id)
            response = make_ready_response(
                request_id=request_id,
                material_version=material_version,
                game_id=game_id,
                game=candidate["game"],
                sources=sources,
            )
        else:
            response = make_insufficient_response(
                request_id=request_id,
                material_version=material_version,
                supported=candidate["supported"],
                gaps=candidate["gaps"],
                source_ids=candidate["source_ids"],
            )

        final_errors = validate_output_contract(response, normalized)
        if final_errors:
            telemetry.validation_errors.extend(final_errors)
            telemetry.error_code = ERROR_INVALID_OUTPUT
            response = make_error_response(
                request_id=request_id,
                material_version=material_version,
                code=ERROR_INVALID_OUTPUT,
                retryable=True,
                message=f"终态契约校验失败：{'; '.join(final_errors[:3])}",
            )
            _log_telemetry(telemetry)
            return GenerationReport(response=response, telemetry=telemetry)

        telemetry.status = response["status"]
        _log_telemetry(telemetry)
        return GenerationReport(response=response, telemetry=telemetry)

    telemetry.error_code = ERROR_INVALID_OUTPUT
    response = make_error_response(
        request_id=request_id,
        material_version=material_version,
        code=ERROR_INVALID_OUTPUT,
        retryable=True,
        message="生成超过最大尝试次数仍未通过校验",
    )
    _log_telemetry(telemetry)
    return GenerationReport(response=response, telemetry=telemetry)


def generate_experience(
    payload: Any,
    *,
    client: Optional[ModelClient] = None,
    max_invalid_output_retries: int = 1,
    game_id_factory: Optional[Callable[[], str]] = None,
) -> Dict[str, Any]:
    """对外主入口：直接返回符合 Version 1 契约的终态字典。"""
    return generate_with_report(
        payload,
        client=client,
        max_invalid_output_retries=max_invalid_output_retries,
        game_id_factory=game_id_factory,
    ).response
