"""DeepSeek 客户端错误映射、两步生成流水线与 CLI 离线契约测试。"""

from __future__ import annotations

import io
import json
import logging
from contextlib import redirect_stdout
from copy import deepcopy
from types import SimpleNamespace
from typing import Any, Dict

import httpx
import openai
import pytest

from generation.cli import main as cli_main
from generation.client import DeepSeekClient, OpenAIConfig
from generation.contracts import (
    ERROR_CONFIGURATION,
    ERROR_INVALID_INPUT,
    ERROR_INVALID_OUTPUT,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_RATE_LIMITED,
    ERROR_TIMEOUT,
    ProviderCallError,
)
from generation.pipeline import generate_experience, generate_with_report
from generation.presets import get_preset_input
from generation.validators import validate_output_contract
from tests.generation_fixtures import (
    FakeModelClient,
    make_gap_example_01_response,
    make_valid_input,
    make_valid_ready_candidate,
    make_valid_ready_review,
)


def _dummy_request() -> httpx.Request:
    return httpx.Request("POST", "https://api.deepseek.com/chat/completions")


def _dummy_response(status_code: int, headers: Dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(
        status_code,
        headers=headers or {},
        request=_dummy_request(),
    )


class _StubCompletions:
    def __init__(self, outcome: Any) -> None:
        self._outcome = outcome
        self.last_kwargs: Dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.last_kwargs = kwargs
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


class _StubSDK:
    def __init__(self, outcome: Any) -> None:
        self.completions = _StubCompletions(outcome)
        self.chat = SimpleNamespace(completions=self.completions)


def test_openai_config_validation_errors():
    with pytest.raises(ProviderCallError) as exc_missing:
        OpenAIConfig.from_env({})
    assert exc_missing.value.code == ERROR_CONFIGURATION
    assert exc_missing.value.retryable is False

    with pytest.raises(ProviderCallError) as exc_bad_url:
        OpenAIConfig.from_env(
            {
                "OPENAI_API_KEY": "sk-test",
                "OPENAI_BASE_URL": "https://api.deepseek.com/chat/completions",
                "MODEL_NAME": "deepseek-chat",
            }
        )
    assert exc_bad_url.value.code == ERROR_CONFIGURATION

    with pytest.raises(ProviderCallError) as exc_bad_thinking:
        OpenAIConfig.from_env(
            {
                "OPENAI_API_KEY": "sk-test",
                "OPENAI_BASE_URL": "https://api.deepseek.com",
                "MODEL_NAME": "deepseek-flash",
                "DEEPSEEK_THINKING": "invalid_mode",
            }
        )
    assert exc_bad_thinking.value.code == ERROR_CONFIGURATION
    assert exc_bad_thinking.value.retryable is False

    cfg_enabled = OpenAIConfig.from_env(
        {
            "OPENAI_API_KEY": "sk-test",
            "OPENAI_BASE_URL": "https://api.deepseek.com",
            "MODEL_NAME": "deepseek-flash",
            "DEEPSEEK_THINKING": "enabled",
        }
    )
    assert cfg_enabled.thinking == "enabled"

    cfg_auto = OpenAIConfig.from_env(
        {
            "OPENAI_API_KEY": "sk-test",
            "OPENAI_BASE_URL": "https://api.deepseek.com",
            "MODEL_NAME": "deepseek-flash",
            "DEEPSEEK_THINKING": "auto",
        }
    )
    assert cfg_auto.thinking == "auto"


def test_deepseek_client_request_params_and_error_classification():
    cfg = OpenAIConfig(
        api_key="sk-test-secret",
        base_url="https://api.deepseek.com",
        model="deepseek-chat",
    )

    # 1. 正常 JSON 响应与参数传递验证
    ok_resp = SimpleNamespace(
        model="deepseek-chat",
        usage=SimpleNamespace(prompt_tokens=11, completion_tokens=22, total_tokens=33),
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content='{"status": "ok"}'),
            )
        ],
    )
    stub_ok = _StubSDK(ok_resp)
    client = DeepSeekClient(cfg, sdk_client=stub_ok)
    res = client.complete_json(
        system_prompt="输出 json",
        user_prompt="分析输入 json",
    )
    assert res.data == {"status": "ok"}
    assert res.usage.total_tokens == 33
    assert stub_ok.completions.last_kwargs["response_format"] == {"type": "json_object"}
    assert stub_ok.completions.last_kwargs["max_tokens"] == 16384
    assert stub_ok.completions.last_kwargs["stream"] is False
    assert stub_ok.completions.last_kwargs["extra_body"] == {"thinking": {"type": "enabled"}}
    assert stub_ok.completions.last_kwargs["reasoning_effort"] == "low"

    stub_non_ds = _StubSDK(ok_resp)
    client_non_ds = DeepSeekClient(
        OpenAIConfig(
            api_key="sk-test-secret",
            base_url="https://example.com/v1",
            model="gpt-4o-mini",
        ),
        sdk_client=stub_non_ds,
    )
    client_non_ds.complete_json(system_prompt="输出 json", user_prompt="分析输入 json")
    assert "extra_body" not in stub_non_ds.completions.last_kwargs
    assert "reasoning_effort" not in stub_non_ds.completions.last_kwargs

    stub_ds_disabled = _StubSDK(ok_resp)
    client_ds_disabled = DeepSeekClient(
        OpenAIConfig(
            api_key="sk-test-secret",
            base_url="https://api.deepseek.com",
            model="deepseek-flash",
            thinking="disabled",
        ),
        sdk_client=stub_ds_disabled,
    )
    client_ds_disabled.complete_json(system_prompt="输出 json", user_prompt="分析输入 json")
    assert stub_ds_disabled.completions.last_kwargs["extra_body"] == {
        "thinking": {"type": "disabled"}
    }
    assert "reasoning_effort" not in stub_ds_disabled.completions.last_kwargs

    stub_ds_low = _StubSDK(ok_resp)
    client_ds_low = DeepSeekClient(
        OpenAIConfig(
            api_key="sk-test-secret",
            base_url="https://api.deepseek.com",
            model="deepseek-flash",
            thinking="low",
        ),
        sdk_client=stub_ds_low,
    )
    client_ds_low.complete_json(system_prompt="输出 json", user_prompt="分析输入 json")
    assert stub_ds_low.completions.last_kwargs["extra_body"] == {"thinking": {"type": "enabled"}}
    assert stub_ds_low.completions.last_kwargs["reasoning_effort"] == "low"

    stub_ds_enabled = _StubSDK(ok_resp)
    client_ds_enabled = DeepSeekClient(
        OpenAIConfig(
            api_key="sk-test-secret",
            base_url="https://api.deepseek.com",
            model="deepseek-flash",
            thinking="enabled",
        ),
        sdk_client=stub_ds_enabled,
    )
    client_ds_enabled.complete_json(system_prompt="输出 json", user_prompt="分析输入 json")
    assert stub_ds_enabled.completions.last_kwargs["extra_body"] == {"thinking": {"type": "enabled"}}
    assert "reasoning_effort" not in stub_ds_enabled.completions.last_kwargs

    # 2. 截断或坏 JSON -> invalid_output
    truncated_resp = SimpleNamespace(
        model="deepseek-chat",
        usage=None,
        choices=[
            SimpleNamespace(
                finish_reason="length",
                message=SimpleNamespace(content='{"status": "ready"'),
            )
        ],
    )
    with pytest.raises(ProviderCallError) as exc_trunc:
        DeepSeekClient(cfg, sdk_client=_StubSDK(truncated_resp)).complete_json(
            system_prompt="json", user_prompt="json"
        )
    assert exc_trunc.value.code == ERROR_INVALID_OUTPUT
    assert exc_trunc.value.retryable is True

    dup_key_resp = SimpleNamespace(
        model="deepseek-chat",
        usage=None,
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content='{"a": 1, "a": 2}'),
            )
        ],
    )
    with pytest.raises(ProviderCallError) as exc_dup:
        DeepSeekClient(cfg, sdk_client=_StubSDK(dup_key_resp)).complete_json(
            system_prompt="json", user_prompt="json"
        )
    assert exc_dup.value.code == ERROR_INVALID_OUTPUT

    # 3. 超时 / 鉴权失败 / 限流 / 不可用
    with pytest.raises(ProviderCallError) as exc_timeout:
        DeepSeekClient(
            cfg, sdk_client=_StubSDK(openai.APITimeoutError(request=_dummy_request()))
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_timeout.value.code == ERROR_TIMEOUT
    assert exc_timeout.value.retryable is True

    with pytest.raises(ProviderCallError) as exc_auth:
        DeepSeekClient(
            cfg,
            sdk_client=_StubSDK(
                openai.AuthenticationError(
                    "invalid key", response=_dummy_response(401), body=None
                )
            ),
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_auth.value.code == ERROR_CONFIGURATION
    assert exc_auth.value.retryable is False
    assert "sk-test-secret" not in exc_auth.value.message

    with pytest.raises(ProviderCallError) as exc_rate:
        DeepSeekClient(
            cfg,
            sdk_client=_StubSDK(
                openai.RateLimitError(
                    "rate limit",
                    response=_dummy_response(429, headers={"retry-after": "3"}),
                    body=None,
                )
            ),
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_rate.value.code == ERROR_RATE_LIMITED
    assert exc_rate.value.retryable is True

    with pytest.raises(ProviderCallError) as exc_conn:
        DeepSeekClient(
            cfg, sdk_client=_StubSDK(openai.APIConnectionError(request=_dummy_request()))
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_conn.value.code == ERROR_PROVIDER_UNAVAILABLE
    assert exc_conn.value.retryable is True

    with pytest.raises(ProviderCallError) as exc_perm:
        DeepSeekClient(
            cfg,
            sdk_client=_StubSDK(
                openai.PermissionDeniedError(
                    "denied", response=_dummy_response(403), body=None
                )
            ),
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_perm.value.code == ERROR_CONFIGURATION
    assert exc_perm.value.retryable is False

    with pytest.raises(ProviderCallError) as exc_not_found:
        DeepSeekClient(
            cfg,
            sdk_client=_StubSDK(
                openai.NotFoundError(
                    "model missing", response=_dummy_response(404), body=None
                )
            ),
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_not_found.value.code == ERROR_CONFIGURATION

    with pytest.raises(ProviderCallError) as exc_500:
        DeepSeekClient(
            cfg,
            sdk_client=_StubSDK(
                openai.InternalServerError(
                    "server error", response=_dummy_response(500), body=None
                )
            ),
        ).complete_json(system_prompt="json", user_prompt="json")
    assert exc_500.value.code == ERROR_PROVIDER_UNAVAILABLE
    assert exc_500.value.retryable is True

    bad_syntax_resp = SimpleNamespace(
        model="deepseek-chat",
        usage=None,
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content="not valid json at all"),
            )
        ],
    )
    with pytest.raises(ProviderCallError) as exc_syntax:
        DeepSeekClient(cfg, sdk_client=_StubSDK(bad_syntax_resp)).complete_json(
            system_prompt="json", user_prompt="json"
        )
    assert exc_syntax.value.code == ERROR_INVALID_OUTPUT


def test_pipeline_empty_evidence_returns_insufficient_without_model_call():
    pkg = make_valid_input()
    pkg["evidence"] = []
    client = FakeModelClient([])
    resp = generate_experience(pkg, client=client)
    assert resp["status"] == "insufficient_material"
    assert resp["gaps"][0]["type"] == "perspective"
    assert resp["source_ids"] == []
    assert client.calls == []
    assert validate_output_contract(resp, pkg) == []


def test_pipeline_ready_two_step_flow_and_redacted_logging(caplog):
    pkg = make_valid_input(reason="SECRET_PLAYER_REASON_DO_NOT_LOG")
    cand = make_valid_ready_candidate()
    rev = make_valid_ready_review()
    client = FakeModelClient([cand, rev])

    with caplog.at_level(logging.INFO, logger="generation.pipeline"):
        report = generate_with_report(
            pkg, client=client, game_id_factory=lambda: "game_fixed_123"
        )

    resp = report.response
    assert resp["status"] == "ready"
    assert resp["schema_version"] == 1
    assert resp["game_id"] == "game_fixed_123"
    assert {s["id"] for s in resp["sources"]} == {"e1", "e2"}
    assert validate_output_contract(resp, pkg) == []

    assert len(client.calls) == 2
    assert report.telemetry.attempts == 1
    assert report.telemetry.gen_usage == {
        "prompt_tokens": 100,
        "completion_tokens": 200,
        "total_tokens": 300,
    }
    assert report.telemetry.review_usage == {
        "prompt_tokens": 100,
        "completion_tokens": 200,
        "total_tokens": 300,
    }
    log_text = caplog.text
    assert "req-valid-01" in log_text
    assert "SECRET_PLAYER_REASON_DO_NOT_LOG" not in log_text
    assert "答主甲自述曾因赶上线跳过压测" not in log_text


def test_pipeline_gap_example_01_confirmed_without_retry():
    gap_input = get_preset_input("gap-example-01")
    gap_raw = make_gap_example_01_response()
    cand_gap = {
        "status": "insufficient_material",
        "supported": gap_raw["supported"],
        "gaps": gap_raw["gaps"],
        "source_ids": gap_raw["source_ids"],
    }
    gap_review = {
        "verdict": "confirm_gap",
        "checked_evidence_ids": ["e1"],
        "missed_evidence_ids": [],
        "reason": "e1 只交代了婚后收款及用钱，未涉及婚前为何要求给足金额。",
    }
    client = FakeModelClient([cand_gap, gap_review])
    report = generate_with_report(gap_input, client=client)

    assert report.response["status"] == "insufficient_material"
    assert report.response["gaps"][0]["type"] == "perspective"
    assert report.response["source_ids"] == ["e1"]
    assert report.telemetry.attempts == 1
    assert len(client.calls) == 2
    assert validate_output_contract(report.response, gap_input) == []


def test_pipeline_rejects_false_gap_and_retries_to_ready():
    pkg = make_valid_input()
    false_gap = {
        "status": "insufficient_material",
        "supported": [{"text": "部分事实", "evidence_ids": ["e1"]}],
        "gaps": [{"type": "perspective", "detail": "假装缺少", "impact": "影响"}],
        "source_ids": ["e1"],
    }
    gap_rejected = {
        "verdict": "reject_gap",
        "checked_evidence_ids": ["e1", "e2"],
        "missed_evidence_ids": ["e2"],
        "reason": "e2 已经补上了缓冲方案依据，不应报缺口。",
    }
    good_cand = make_valid_ready_candidate()
    good_rev = make_valid_ready_review()
    client = FakeModelClient([false_gap, gap_rejected, good_cand, good_rev])
    report = generate_with_report(pkg, client=client, max_invalid_output_retries=1)

    assert report.response["status"] == "ready"
    assert report.telemetry.attempts == 2
    assert report.telemetry.gen_usage == {
        "prompt_tokens": 200,
        "completion_tokens": 400,
        "total_tokens": 600,
    }


def test_pipeline_rejects_bad_branches_and_recovers_or_fails():
    pkg = make_valid_input()
    bad_cand = make_valid_ready_candidate()
    bad_cand["game"]["act1"]["options"][0]["act2"]["uses_change_id"] = "chg_ship"

    # 1. 一次有针对性的重生成后恢复成功
    good_cand = make_valid_ready_candidate()
    good_rev = make_valid_ready_review()
    client_recover = FakeModelClient([bad_cand, good_cand, good_rev])
    report_ok = generate_with_report(
        pkg, client=client_recover, max_invalid_output_retries=1
    )
    assert report_ok.response["status"] == "ready"
    assert report_ok.telemetry.attempts == 2
    assert "previous_validation_errors" in client_recover.calls[1]["user_prompt"]

    # 2. 持续跨分支错误 -> 返回 invalid_output
    client_fail = FakeModelClient([bad_cand, deepcopy(bad_cand)])
    resp_fail = generate_experience(pkg, client=client_fail, max_invalid_output_retries=1)
    assert resp_fail["status"] == "error"
    assert resp_fail["error"]["code"] == ERROR_INVALID_OUTPUT
    assert validate_output_contract(resp_fail, pkg) == []


def test_pipeline_rejects_misattribution_spoiler_and_provider_errors():
    pkg = make_valid_input()
    cand = make_valid_ready_candidate()

    # 1. 独立复核发现错归因或提前剧透 -> invalid_output
    rev_spoiler = make_valid_ready_review()
    rev_spoiler["verdict"] = "reject"
    rev_spoiler["issues"] = [
        {
            "category": "premature_disclosure",
            "claim_ids": ["c1"],
            "evidence_ids": ["e1"],
            "reason": "提前在第一幕暴露上线次日才出现的故障。",
        }
    ]
    client_spoiler = FakeModelClient([cand, rev_spoiler, deepcopy(cand), deepcopy(rev_spoiler)])
    resp_spoiler = generate_experience(pkg, client=client_spoiler)
    assert resp_spoiler["status"] == "error"
    assert resp_spoiler["error"]["code"] == ERROR_INVALID_OUTPUT

    # 2. 超时立刻返回 timeout 且不循环浪费重试
    timeout_client = FakeModelClient(
        [ProviderCallError(code=ERROR_TIMEOUT, retryable=True, message="请求超时")]
    )
    resp_timeout = generate_experience(pkg, client=timeout_client)
    assert resp_timeout["status"] == "error"
    assert resp_timeout["error"]["code"] == ERROR_TIMEOUT
    assert resp_timeout["error"]["retryable"] is True
    assert len(timeout_client.calls) == 1

    # 3. 缺密钥 / 鉴权失败返回 configuration_error
    resp_no_env = generate_experience(pkg, client=None)
    assert resp_no_env["status"] == "error"
    assert resp_no_env["error"]["code"] == ERROR_CONFIGURATION
    assert resp_no_env["error"]["retryable"] is False

    # 4. 非法输入返回 invalid_input
    bad_pkg = make_valid_input(vote_stance_id="invalid_stance")
    resp_bad_in = generate_experience(bad_pkg, client=FakeModelClient([]))
    assert resp_bad_in["status"] == "error"
    assert resp_bad_in["error"]["code"] == ERROR_INVALID_INPUT


def test_cli_offline_dump_and_validate_output(tmp_path):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli_main(["--preset", "high-bride-price-pay", "--dump-input"])
    assert rc == 0
    dumped = json.loads(buf.getvalue())
    assert dumped["vote"]["stance_id"] == "pay_first"
    assert len(dumped["evidence"]) == 5

    out_file = tmp_path / "gap_out.json"
    out_file.write_text(
        json.dumps(make_gap_example_01_response(), ensure_ascii=False),
        encoding="utf-8",
    )
    val_buf = io.StringIO()
    with redirect_stdout(val_buf):
        rc_val = cli_main(
            [
                "--preset",
                "gap-example-01",
                "--validate-output",
                str(out_file),
                "--json-only",
            ]
        )
    assert rc_val == 0
    assert json.loads(val_buf.getvalue())["status"] == "insufficient_material"


def test_cli_without_env_returns_configuration_error_json(monkeypatch):
    for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MODEL_NAME", "DEEPSEEK_THINKING"):
        monkeypatch.delenv(key, raising=False)
    out_buf = io.StringIO()
    with redirect_stdout(out_buf):
        rc = cli_main(["--preset", "high-bride-price-pay", "--json-only"])
    assert rc == 1
    parsed = json.loads(out_buf.getvalue())
    assert parsed["status"] == "error"
    assert parsed["error"]["code"] == ERROR_CONFIGURATION


def test_cli_thinking_flag_parsing():
    from generation.cli import build_parser

    default_args = build_parser().parse_args(["--preset", "high-bride-price-pay"])
    assert default_args.thinking is None

    low_args = build_parser().parse_args(
        ["--preset", "high-bride-price-pay", "--thinking", "low"]
    )
    assert low_args.thinking == "low"

    enabled_args = build_parser().parse_args(
        ["--preset", "high-bride-price-pay", "--thinking", "enabled"]
    )
    assert enabled_args.thinking == "enabled"

    auto_args = build_parser().parse_args(
        ["--preset", "high-bride-price-pay", "--thinking", "auto"]
    )
    assert auto_args.thinking == "auto"
