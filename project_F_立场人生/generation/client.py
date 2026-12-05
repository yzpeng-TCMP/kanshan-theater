"""DeepSeek OpenAI 兼容客户端封装与异常分类。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from time import monotonic
from typing import Any, Dict, Mapping, Optional, Protocol
from urllib.parse import urlsplit

import openai

from generation.contracts import (
    ERROR_CONFIGURATION,
    ERROR_INVALID_OUTPUT,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_RATE_LIMITED,
    ERROR_TIMEOUT,
    ModelResponse,
    ProviderCallError,
    TokenUsage,
    parse_strict_json,
)

DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_TOKENS = 16384
THINKING_MODES = ("disabled", "low", "enabled", "auto")


class ModelClient(Protocol):
    """生成与复核流程依赖的模型调用协议（便于测试注入替身）。"""

    @property
    def model_name(self) -> str:
        ...

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        ...


@dataclass(frozen=True)
class OpenAIConfig:
    """OpenAI 兼容接口的服务端运行配置。"""

    api_key: str
    base_url: str
    model: str
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    max_tokens: int = DEFAULT_MAX_TOKENS
    thinking: Optional[str] = None

    @classmethod
    def from_env(
        cls,
        env: Optional[Mapping[str, str]] = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        thinking: Optional[str] = None,
    ) -> "OpenAIConfig":
        source = os.environ if env is None else env
        api_key = (source.get("OPENAI_API_KEY") or "").strip()
        base_url = (source.get("OPENAI_BASE_URL") or "").strip()
        model = (source.get("MODEL_NAME") or "").strip()
        raw_thinking = thinking if thinking is not None else source.get("DEEPSEEK_THINKING")
        normalized_thinking = _normalize_thinking_mode(raw_thinking)

        missing = []
        if not api_key:
            missing.append("OPENAI_API_KEY")
        if not base_url:
            missing.append("OPENAI_BASE_URL")
        if not model:
            missing.append("MODEL_NAME")
        if missing:
            raise ProviderCallError(
                code=ERROR_CONFIGURATION,
                retryable=False,
                message=f"缺少必要的模型环境变量：{', '.join(missing)}",
            )

        if not _is_valid_base_url(base_url):
            raise ProviderCallError(
                code=ERROR_CONFIGURATION,
                retryable=False,
                message="OPENAI_BASE_URL 格式无效（须为不含 /chat/completions 后缀的 http/https 基础地址）",
            )

        return cls(
            api_key=api_key,
            base_url=base_url.rstrip("/"),
            model=model,
            timeout=timeout,
            max_tokens=max_tokens,
            thinking=normalized_thinking,
        )


def _normalize_thinking_mode(raw_mode: Optional[str]) -> Optional[str]:
    if raw_mode is None:
        return None
    cleaned = raw_mode.strip().lower()
    if not cleaned:
        return None
    if cleaned not in THINKING_MODES:
        raise ProviderCallError(
            code=ERROR_CONFIGURATION,
            retryable=False,
            message=f"DEEPSEEK_THINKING 配置无效（仅支持 {', '.join(THINKING_MODES)}）",
        )
    return cleaned


def _is_deepseek_host(base_url: str) -> bool:
    host = (urlsplit(base_url).hostname or "").lower()
    return host == "deepseek.com" or host.endswith(".deepseek.com")


def _resolve_thinking_kwargs(base_url: str, thinking: Optional[str]) -> Dict[str, Any]:
    mode = _normalize_thinking_mode(thinking)
    if mode is None:
        mode = "disabled" if _is_deepseek_host(base_url) else "auto"
    if mode == "disabled":
        return {"extra_body": {"thinking": {"type": "disabled"}}}
    if mode == "low":
        return {
            "extra_body": {"thinking": {"type": "enabled"}},
            "reasoning_effort": "low",
        }
    if mode == "enabled":
        return {"extra_body": {"thinking": {"type": "enabled"}}}
    return {}


def _is_valid_base_url(raw_url: str) -> bool:
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return False
    if parsed.path.rstrip("/").endswith("/chat/completions"):
        return False
    return True


def _extract_usage(response: Any) -> TokenUsage:
    usage = getattr(response, "usage", None)
    if usage is None:
        return TokenUsage()
    if isinstance(usage, Mapping):
        return TokenUsage(
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens"),
        )
    return TokenUsage(
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
        total_tokens=getattr(usage, "total_tokens", None),
    )


def _retry_after_hint(exc: Any) -> str:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers and "retry-after" in headers:
        return f"（请等待 {headers['retry-after']} 秒后重试）"
    return ""


def _classify_openai_error(exc: Exception, elapsed_ms: int) -> ProviderCallError:
    if isinstance(exc, (openai.APITimeoutError, TimeoutError)):
        return ProviderCallError(
            code=ERROR_TIMEOUT,
            retryable=True,
            message="模型请求超时，请稍后重试",
            elapsed_ms=elapsed_ms,
        )
    if isinstance(exc, openai.RateLimitError):
        return ProviderCallError(
            code=ERROR_RATE_LIMITED,
            retryable=True,
            message=f"模型服务限流，请稍后重试{_retry_after_hint(exc)}",
            elapsed_ms=elapsed_ms,
        )
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)):
        return ProviderCallError(
            code=ERROR_CONFIGURATION,
            retryable=False,
            message="模型鉴权失败或无权访问指定模型，请核对服务端配置",
            elapsed_ms=elapsed_ms,
        )
    if isinstance(exc, openai.BadRequestError):
        return ProviderCallError(
            code=ERROR_CONFIGURATION,
            retryable=False,
            message="模型请求参数或模型标识不被服务商接受，请核对配置",
            elapsed_ms=elapsed_ms,
        )
    if isinstance(
        exc,
        (
            openai.LengthFinishReasonError,
            openai.ContentFilterFinishReasonError,
            openai.APIResponseValidationError,
        ),
    ):
        return ProviderCallError(
            code=ERROR_INVALID_OUTPUT,
            retryable=True,
            message="模型返回被截断或未按结构化格式完成",
            elapsed_ms=elapsed_ms,
        )
    if isinstance(
        exc,
        (
            openai.APIConnectionError,
            openai.InternalServerError,
            openai.APIStatusError,
            openai.OpenAIError,
        ),
    ):
        return ProviderCallError(
            code=ERROR_PROVIDER_UNAVAILABLE,
            retryable=True,
            message="模型服务暂不可用，请稍后重试",
            elapsed_ms=elapsed_ms,
        )
    return ProviderCallError(
        code=ERROR_PROVIDER_UNAVAILABLE,
        retryable=True,
        message="模型调用发生未预期网络或服务异常",
        elapsed_ms=elapsed_ms,
    )


class DeepSeekClient:
    """基于官方 openai SDK 的 DeepSeek JSON 结构化调用客户端。"""

    def __init__(
        self,
        config: OpenAIConfig,
        *,
        sdk_client: Any = None,
    ) -> None:
        self.config = config
        self._sdk = sdk_client or openai.OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.timeout,
            max_retries=0,
        )

    @classmethod
    def from_env(
        cls,
        env: Optional[Mapping[str, str]] = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        thinking: Optional[str] = None,
    ) -> "DeepSeekClient":
        config = OpenAIConfig.from_env(
            env,
            timeout=timeout,
            max_tokens=max_tokens,
            thinking=thinking,
        )
        return cls(config)

    @property
    def model_name(self) -> str:
        return self.config.model

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        effective_max_tokens = self.config.max_tokens if max_tokens is None else max_tokens
        request_kwargs: Dict[str, Any] = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": effective_max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        request_kwargs.update(
            _resolve_thinking_kwargs(self.config.base_url, self.config.thinking)
        )

        started = monotonic()
        try:
            response = self._sdk.chat.completions.create(**request_kwargs)
        except Exception as exc:
            elapsed_ms = round((monotonic() - started) * 1000)
            raise _classify_openai_error(exc, elapsed_ms) from exc

        elapsed_ms = round((monotonic() - started) * 1000)
        usage = _extract_usage(response)
        choices = getattr(response, "choices", None) or []
        if not choices:
            raise ProviderCallError(
                code=ERROR_INVALID_OUTPUT,
                retryable=True,
                message="模型返回空的 choices 列表",
                elapsed_ms=elapsed_ms,
            )

        choice = choices[0]
        finish_reason = getattr(choice, "finish_reason", None)
        if finish_reason not in (None, "stop"):
            raise ProviderCallError(
                code=ERROR_INVALID_OUTPUT,
                retryable=True,
                message=f"模型输出未正常结束（finish_reason={finish_reason}）",
                elapsed_ms=elapsed_ms,
            )

        message = getattr(choice, "message", None)
        content = getattr(message, "content", None)
        try:
            parsed = parse_strict_json(content)
        except ValueError as exc:
            raise ProviderCallError(
                code=ERROR_INVALID_OUTPUT,
                retryable=True,
                message=f"模型输出不是合法的单一 JSON 对象：{exc}",
                elapsed_ms=elapsed_ms,
            ) from exc

        return ModelResponse(
            data=parsed,
            elapsed_ms=elapsed_ms,
            usage=usage,
            model=getattr(response, "model", None) or self.config.model,
            finish_reason=finish_reason,
        )
