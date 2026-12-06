"""知乎问题链接规范化、zhihu-cli 命令探测与回答解析适配器。"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from generation.contracts import (
    EVIDENCE_KIND_EXCERPT,
    EVIDENCE_KIND_SUMMARY,
)
from sources.models import (
    SOURCE_ERROR_AUTH,
    SOURCE_ERROR_INVALID_URL,
    SOURCE_ERROR_RATE_LIMITED,
    SOURCE_ERROR_TIMEOUT,
    SOURCE_ERROR_UNAVAILABLE,
    SOURCE_ERROR_UPSTREAM,
    SourceError,
)

_QUESTION_PATH_RE = re.compile(r"^/question/(\d+)(?:/.*)?$")
_ANSWER_PATH_RE = re.compile(r"/answer/([A-Za-z0-9_-]+)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ALLOWED_ZHIHU_HOSTS = {"www.zhihu.com", "zhihu.com", "m.zhihu.com"}
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_LOCAL_WRAPPER_PATH = _PROJECT_ROOT.parent / "tools" / "zhihu-cli.sh"


def extract_question_id_from_url(raw_url: str) -> Optional[str]:
    """从知乎链接中提取 /question/<数字ID>，非问题链接返回 None。"""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return None
    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_ZHIHU_HOSTS:
        return None
    match = _QUESTION_PATH_RE.match(parsed.path.rstrip("/") or "/")
    return match.group(1) if match else None


def extract_answer_token_from_url(raw_url: str) -> Optional[str]:
    """从知乎回答链接中提取 /answer/<token>，无回答编号返回 None。"""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return None
    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return None
    match = _ANSWER_PATH_RE.search(parsed.path or "")
    return match.group(1) if match else None


def canonicalize_item_dedup_key(raw_url: str, token: str = "") -> str:
    """生成跨 question answers 与 search zhihu（含 UTM 参数）的去重键。"""
    ans_token = extract_answer_token_from_url(raw_url)
    if ans_token:
        return f"answer:{ans_token}"
    clean_token = (token or "").strip()
    if clean_token:
        return f"token:{clean_token}"
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    try:
        parsed = urlsplit(cleaned)
        host = (parsed.hostname or "").lower()
        path = parsed.path.rstrip("/")
        return f"url:{host}{path}"
    except ValueError:
        return f"raw:{cleaned}"


def normalize_zhihu_question_url(raw_url: str) -> Tuple[str, str]:
    """校验并规范化知乎问题链接，返回 (canonical_url, question_id)。"""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise SourceError(
            code=SOURCE_ERROR_INVALID_URL,
            retryable=False,
            message="请先粘贴知乎问题链接（例如 https://www.zhihu.com/question/1905619148186317842）。",
        )
    if not cleaned.startswith(("http://", "https://")):
        if cleaned.startswith(("www.zhihu.com/", "zhihu.com/", "m.zhihu.com/")):
            cleaned = "https://" + cleaned
        else:
            raise SourceError(
                code=SOURCE_ERROR_INVALID_URL,
                retryable=False,
                message="链接格式无效，仅支持 https://www.zhihu.com/question/<数字ID> 格式的知乎问题链接。",
            )
    try:
        parsed = urlsplit(cleaned)
    except ValueError as exc:
        raise SourceError(
            code=SOURCE_ERROR_INVALID_URL,
            retryable=False,
            message="无法解析所输入的链接格式。",
        ) from exc

    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in _ALLOWED_ZHIHU_HOSTS:
        raise SourceError(
            code=SOURCE_ERROR_INVALID_URL,
            retryable=False,
            message="仅支持知乎问题链接（www.zhihu.com/question/<数字ID>）。",
        )

    match = _QUESTION_PATH_RE.match(parsed.path.rstrip("/") or "/")
    if not match:
        raise SourceError(
            code=SOURCE_ERROR_INVALID_URL,
            retryable=False,
            message="未识别到知乎问题编号，请粘贴包含 /question/<数字ID> 的链接。",
        )
    qid = match.group(1)
    return f"https://www.zhihu.com/question/{qid}", qid


def resolve_zhihu_cli_command(
    env: Optional[Mapping[str, str]] = None,
    *,
    local_wrapper: Optional[Path] = None,
) -> List[str]:
    """按约定顺序解析知乎 CLI 调用命令：ZHIHU_CLI_BIN -> 本地 ../tools/zhihu-cli.sh -> PATH。"""
    source_env = os.environ if env is None else env
    configured_bin = (source_env.get("ZHIHU_CLI_BIN") or "").strip()
    if configured_bin:
        bin_path = Path(configured_bin)
        if bin_path.is_file() and os.access(bin_path, os.X_OK):
            return [str(bin_path)]
        raise SourceError(
            code=SOURCE_ERROR_UNAVAILABLE,
            retryable=False,
            message="环境变量 ZHIHU_CLI_BIN 指向的知乎 CLI 不可执行，请核对部署配置。",
        )

    wrapper = _LOCAL_WRAPPER_PATH if local_wrapper is None else local_wrapper
    if wrapper.is_file() and os.access(wrapper, os.R_OK):
        return ["sh", str(wrapper)]

    found = shutil.which("zhihu-cli", path=source_env.get("PATH"))
    if found:
        return [found]

    raise SourceError(
        code=SOURCE_ERROR_UNAVAILABLE,
        retryable=False,
        message="服务端尚未安装 zhihu-cli（也未找到本地 ../tools/zhihu-cli.sh 包装器）。",
    )


def _strip_html(text: str) -> str:
    no_tags = _HTML_TAG_RE.sub("", text)
    unescaped = html.unescape(no_tags)
    return " ".join(unescaped.split()).strip()


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _classify_cli_failure(
    returncode: int,
    stdout: str,
    stderr: str,
) -> SourceError:
    payload: Optional[Mapping[str, Any]] = None
    try:
        parsed = json.loads(stdout)
        if isinstance(parsed, Mapping):
            payload = parsed
    except (TypeError, ValueError):
        payload = None

    err_obj = payload.get("error") if isinstance(payload, Mapping) else None
    err_code = str(err_obj.get("code") or "") if isinstance(err_obj, Mapping) else ""
    api_code = payload.get("Code") if isinstance(payload, Mapping) else None
    combined = f"{err_code} {stderr}".upper()

    if returncode == 3 or err_code in ("AUTH_REQUIRED", "AUTH_INVALID", "KEYCHAIN_UNAVAILABLE") or api_code == 20001 or "ACCESS SECRET" in combined:
        return SourceError(
            code=SOURCE_ERROR_AUTH,
            retryable=False,
            message="知乎开放平台凭证未配置或已失效，请维护者核对服务端 ZHIHU_ACCESS_SECRET。",
        )
    if returncode == 4 or api_code in (30001, 30002):
        return SourceError(
            code=SOURCE_ERROR_RATE_LIMITED,
            retryable=True,
            message="知乎开放平台接口触发限流或当日额度不足，请稍后再试。",
        )
    if returncode == 5 or err_code in ("NETWORK_ERROR", "TIMEOUT"):
        return SourceError(
            code=SOURCE_ERROR_TIMEOUT,
            retryable=True,
            message="连接知乎开放平台超时或网络波动，请稍后重试。",
        )
    return SourceError(
        code=SOURCE_ERROR_UPSTREAM,
        retryable=True,
        message="知乎开放平台取材返回异常，请稍后重试。",
    )


def parse_answers_payload(
    payload: Mapping[str, Any],
    *,
    canonical_url: str,
    question_id: str,
) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """将 zhihu-cli question answers / search 响应转为规范化 evidence[] 列表。"""
    if payload.get("ok") is False:
        raise _classify_cli_failure(6, json.dumps(payload, ensure_ascii=False), "")

    api_code = payload.get("Code")
    if api_code is not None and api_code != 0:
        raise _classify_cli_failure(6, json.dumps(payload, ensure_ascii=False), "")

    data = payload.get("Data")
    if not isinstance(data, Mapping):
        return None, []

    detected_title: Optional[str] = None
    question_obj = data.get("Question")
    if isinstance(question_obj, Mapping) and isinstance(question_obj.get("Title"), str):
        detected_title = _strip_html(question_obj["Title"]) or None
    elif isinstance(data.get("Title"), str):
        detected_title = _strip_html(data["Title"]) or None

    raw_items = data.get("Items")
    if not isinstance(raw_items, list):
        return detected_title, []

    evidence: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, Mapping):
            continue
        if detected_title is None and isinstance(item.get("Title"), str):
            detected_title = _strip_html(item["Title"]) or None

        content_text = _strip_html(str(item.get("ContentText") or item.get("Content") or ""))
        summary_text = _strip_html(str(item.get("Summary") or ""))
        if content_text:
            text = content_text
            kind = EVIDENCE_KIND_EXCERPT
            limits = "来自知乎开放平台返回的回答节选，未包含完整上下文或后续更新。"
        elif summary_text:
            text = summary_text
            kind = EVIDENCE_KIND_SUMMARY
            limits = "来自知乎 question answers 接口返回的回答摘要（非全文），仅作定位与核查。"
        else:
            continue

        token = str(item.get("ContentToken") or item.get("ContentID") or f"{question_id}-{idx}")
        url = str(item.get("Url") or "").strip()
        if not url:
            url = f"{canonical_url}/answer/{token}"

        raw_author = _strip_html(str(item.get("AuthorName") or ""))
        attribution = raw_author if raw_author else f"知乎答主 #{len(evidence) + 1}"

        evidence.append(
            {
                "id": f"e{len(evidence) + 1}",
                "url": url,
                "attribution": attribution,
                "account_id": f"zhihu-answer-{token}",
                "kind": kind,
                "text": text,
                "limits": limits,
            }
        )

    return detected_title, evidence


def parse_search_payload(payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """将 zhihu-cli search zhihu 响应解析为规范化候选项列表（含 Title/AuthorName/ContentText/Url）。"""
    if payload.get("ok") is False:
        raise _classify_cli_failure(6, json.dumps(payload, ensure_ascii=False), "")

    api_code = payload.get("Code")
    if api_code is not None and api_code != 0:
        raise _classify_cli_failure(6, json.dumps(payload, ensure_ascii=False), "")

    data = payload.get("Data")
    if not isinstance(data, Mapping):
        return []

    raw_items = data.get("Items")
    if not isinstance(raw_items, list):
        return []

    parsed: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, Mapping):
            continue
        title = _strip_html(str(item.get("Title") or ""))
        content_text = _strip_html(
            str(item.get("ContentText") or item.get("Content") or "")
        )
        url = str(item.get("Url") or "").strip()
        if not content_text and not title:
            continue

        author_name = _strip_html(str(item.get("AuthorName") or ""))
        content_id = str(
            item.get("ContentID")
            or item.get("ContentToken")
            or extract_answer_token_from_url(url)
            or f"search-{idx}"
        ).strip()
        content_type = str(item.get("ContentType") or "").strip().lower()
        parsed.append(
            {
                "title": title or None,
                "url": url,
                "content_id": content_id,
                "content_type": content_type,
                "author_name": author_name or None,
                "text": content_text,
                "kind": EVIDENCE_KIND_EXCERPT if content_text else None,
                "vote_up_count": _safe_int(item.get("VoteUpCount"), 0),
                "comment_count": _safe_int(item.get("CommentCount"), 0),
                "question_id": extract_question_id_from_url(url),
                "answer_token": extract_answer_token_from_url(url),
            }
        )
    return parsed


RunnerFn = Callable[..., subprocess.CompletedProcess]


class ZhihuCLIAdapter:
    """封装知乎 CLI 子进程调用，支持测试注入 runner 而不消耗真实额度。"""

    def __init__(
        self,
        *,
        cli_cmd: Optional[Sequence[str]] = None,
        timeout: float = 20.0,
        runner: Optional[RunnerFn] = None,
        env: Optional[Mapping[str, str]] = None,
        local_wrapper: Optional[Path] = None,
    ) -> None:
        self._cli_cmd = list(cli_cmd) if cli_cmd is not None else None
        self.timeout = timeout
        self._runner = runner or subprocess.run
        self._env = dict(env) if env is not None else None
        self._local_wrapper = local_wrapper

    def _run_cli_json(self, subargs: Sequence[str]) -> Mapping[str, Any]:
        cmd_prefix = (
            list(self._cli_cmd)
            if self._cli_cmd is not None
            else resolve_zhihu_cli_command(
                self._env, local_wrapper=self._local_wrapper
            )
        )
        args = cmd_prefix + list(subargs)
        run_env = os.environ.copy() if self._env is None else dict(self._env)

        try:
            completed = self._runner(
                args,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                env=run_env,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SourceError(
                code=SOURCE_ERROR_TIMEOUT,
                retryable=True,
                message="调用知乎 CLI 超时，请稍后重试。",
            ) from exc
        except OSError as exc:
            raise SourceError(
                code=SOURCE_ERROR_UNAVAILABLE,
                retryable=False,
                message="无法启动知乎 CLI 可执行文件，请核对运行环境配置。",
            ) from exc

        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        if completed.returncode != 0:
            raise _classify_cli_failure(completed.returncode, stdout, stderr)

        try:
            payload = json.loads(stdout)
        except ValueError as exc:
            raise SourceError(
                code=SOURCE_ERROR_UPSTREAM,
                retryable=True,
                message="知乎 CLI 返回了无法解析的响应格式。",
            ) from exc
        if not isinstance(payload, Mapping):
            raise SourceError(
                code=SOURCE_ERROR_UPSTREAM,
                retryable=True,
                message="知乎 CLI 返回了非 JSON 对象结构。",
            )
        return payload

    def fetch_question_answers(
        self,
        canonical_url: str,
        *,
        question_id: str,
        limit: int = 10,
    ) -> Tuple[Optional[str], List[Dict[str, Any]]]:
        payload = self._run_cli_json(
            [
                "question",
                "answers",
                "--question-url",
                canonical_url,
                "--limit",
                str(max(1, min(50, limit))),
            ]
        )
        return parse_answers_payload(
            payload,
            canonical_url=canonical_url,
            question_id=question_id,
        )

    def search_zhihu(
        self,
        query: str,
        *,
        count: int = 10,
    ) -> List[Dict[str, Any]]:
        clean_query = " ".join((query or "").split()).strip()
        if not clean_query:
            return []
        clamped = max(1, min(10, count))
        payload = self._run_cli_json(
            [
                "search",
                "zhihu",
                "--query",
                clean_query,
                "--count",
                str(clamped),
            ]
        )
        return parse_search_payload(payload)
