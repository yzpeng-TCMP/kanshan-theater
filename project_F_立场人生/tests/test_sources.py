"""知乎取材模块 sources/ 离线单元测试（全程使用 mock runner，不消耗真实知乎额度）。"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import pytest

from sources.curated import (
    CURATED_DEBUT_URL,
    CURATED_DEBUT_VERSION,
    get_curated_debut_snapshot,
    is_curated_debut_url,
)
from sources.models import (
    SOURCE_ERROR_AUTH,
    SOURCE_ERROR_INVALID_URL,
    SOURCE_ERROR_RATE_LIMITED,
    SOURCE_ERROR_TIMEOUT,
    SOURCE_ERROR_UNAVAILABLE,
    SOURCE_ERROR_UPSTREAM,
    SOURCE_MODE_CURATED,
    SOURCE_MODE_ZHIHU_ONLINE,
    SourceError,
)
from sources.service import SourceService
from sources.zhihu_cli import (
    ZhihuCLIAdapter,
    normalize_zhihu_question_url,
    parse_answers_payload,
    resolve_zhihu_cli_command,
)
from storage.repository import SQLiteRepository


def _completed(
    stdout: str = "",
    stderr: str = "",
    returncode: int = 0,
) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=["zhihu-cli"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def test_curated_debut_snapshot_has_five_checked_evidences_and_zero_cli_calls():
    called: List[Any] = []

    def _forbid_runner(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
        called.append(args)
        raise AssertionError("首演题不应调用知乎 CLI")

    adapter = ZhihuCLIAdapter(cli_cmd=["zhihu-cli"], runner=_forbid_runner)
    service = SourceService(zhihu_adapter=adapter)

    snap = service.get_debut_snapshot()
    assert snap.source_mode == SOURCE_MODE_CURATED
    assert snap.material_version == CURATED_DEBUT_VERSION
    assert snap.canonical_url == CURATED_DEBUT_URL
    assert [e["id"] for e in snap.evidence] == ["e1", "e2", "e3", "e4", "e5"]

    # 通过带参数的移动端或答案子路径导入首演题链接时，同样命中 curated 且不耗额度
    snap_via_url = service.load_question_url(
        "https://m.zhihu.com/question/1905619148186317842/answer/999?utm_source=test"
    )
    assert snap_via_url.source_mode == SOURCE_MODE_CURATED
    assert snap_via_url.material_version == CURATED_DEBUT_VERSION
    assert is_curated_debut_url(snap_via_url.canonical_url) is True
    assert called == []


@pytest.mark.parametrize(
    "raw_url,expected_url,expected_qid",
    [
        (
            "https://www.zhihu.com/question/123456789",
            "https://www.zhihu.com/question/123456789",
            "123456789",
        ),
        (
            "https://m.zhihu.com/question/123456789/answer/987654?utm_id=1",
            "https://www.zhihu.com/question/123456789",
            "123456789",
        ),
        (
            "www.zhihu.com/question/452591842/",
            "https://www.zhihu.com/question/452591842",
            "452591842",
        ),
    ],
)
def test_normalize_zhihu_question_url_valid(
    raw_url: str, expected_url: str, expected_qid: str
):
    canonical, qid = normalize_zhihu_question_url(raw_url)
    assert canonical == expected_url
    assert qid == expected_qid


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "https://example.com/question/12345",
        "https://zhuanlan.zhihu.com/p/376830879",
        "https://www.zhihu.com/question/not-a-number",
        "not-a-url",
    ],
)
def test_normalize_zhihu_question_url_rejects_invalid(bad_url: str):
    with pytest.raises(SourceError) as exc_info:
        normalize_zhihu_question_url(bad_url)
    assert exc_info.value.code == SOURCE_ERROR_INVALID_URL
    assert exc_info.value.retryable is False


def test_resolve_zhihu_cli_command_priority(tmp_path: Path):
    custom_bin = tmp_path / "custom-zhihu-cli"
    custom_bin.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    custom_bin.chmod(custom_bin.stat().st_mode | stat.S_IEXEC)

    wrapper = tmp_path / "zhihu-cli.sh"
    wrapper.write_text("#!/bin/sh\necho wrapper\n", encoding="utf-8")

    bin_dir = tmp_path / "path_bin"
    bin_dir.mkdir()
    path_bin = bin_dir / "zhihu-cli"
    path_bin.write_text("#!/bin/sh\necho path\n", encoding="utf-8")
    path_bin.chmod(path_bin.stat().st_mode | stat.S_IEXEC)

    # 1. ZHIHU_CLI_BIN 优先
    assert resolve_zhihu_cli_command(
        {"ZHIHU_CLI_BIN": str(custom_bin), "PATH": str(bin_dir)},
        local_wrapper=wrapper,
    ) == [str(custom_bin)]

    # 2. 未配置 ZHIHU_CLI_BIN 时优先本地 ../tools/zhihu-cli.sh
    assert resolve_zhihu_cli_command(
        {"PATH": str(bin_dir)},
        local_wrapper=wrapper,
    ) == ["sh", str(wrapper)]

    # 3. 无本地 wrapper 时回退 PATH 中的 zhihu-cli
    assert resolve_zhihu_cli_command(
        {"PATH": str(bin_dir)},
        local_wrapper=tmp_path / "missing.sh",
    ) == [str(path_bin)]

    # 4. 全部缺失 -> zhihu_unavailable
    with pytest.raises(SourceError) as exc_missing:
        resolve_zhihu_cli_command(
            {"PATH": ""},
            local_wrapper=tmp_path / "missing.sh",
        )
    assert exc_missing.value.code == SOURCE_ERROR_UNAVAILABLE
    assert exc_missing.value.retryable is False

    # 5. ZHIHU_CLI_BIN 指向不存在文件 -> zhihu_unavailable
    with pytest.raises(SourceError) as exc_bad_bin:
        resolve_zhihu_cli_command(
            {"ZHIHU_CLI_BIN": str(tmp_path / "nope")},
            local_wrapper=wrapper,
        )
    assert exc_bad_bin.value.code == SOURCE_ERROR_UNAVAILABLE


def test_parse_answers_payload_distinguishes_excerpt_summary_and_empty():
    payload = {
        "Code": 0,
        "Data": {
            "Question": {"Title": "<b>租房合同提前解约</b>该扣押金吗？"},
            "Items": [
                {
                    "ContentType": "answer",
                    "ContentToken": "ans101",
                    "Url": "https://www.zhihu.com/question/777888/answer/ans101",
                    "AuthorName": "租客小陈",
                    "ContentText": "<p>我提前一个月通知房东并帮忙找好下家，但仍被扣了全部押金。</p>",
                },
                {
                    "ContentType": "answer",
                    "ContentToken": "ans102",
                    "Url": "https://www.zhihu.com/question/777888/answer/ans102",
                    "Summary": "房东称临时空置期造成损失，按合同条款扣留押金。",
                },
                {
                    "ContentType": "answer",
                    "ContentToken": "ans103",
                    "Summary": "   ",
                },
            ],
        },
    }
    title, evidence = parse_answers_payload(
        payload,
        canonical_url="https://www.zhihu.com/question/777888",
        question_id="777888",
    )
    assert title == "租房合同提前解约该扣押金吗？"
    assert len(evidence) == 2
    assert evidence[0]["id"] == "e1"
    assert evidence[0]["kind"] == "original_excerpt"
    assert evidence[0]["attribution"] == "租客小陈"
    assert "<p>" not in evidence[0]["text"]
    assert evidence[1]["id"] == "e2"
    assert evidence[1]["kind"] == "search_summary"
    assert evidence[1]["attribution"] == "知乎答主 #2"

    # 取材成功但无可用正文：返回空列表而不是抛 SourceError
    empty_title, empty_ev = parse_answers_payload(
        {"Code": 0, "Data": {"Title": "冷门问题", "Items": []}},
        canonical_url="https://www.zhihu.com/question/777889",
        question_id="777889",
    )
    assert empty_title == "冷门问题"
    assert empty_ev == []


@pytest.mark.parametrize(
    "returncode,stdout,stderr,expected_code,expected_retryable",
    [
        (
            3,
            json.dumps({"ok": False, "error": {"code": "AUTH_REQUIRED"}}),
            "",
            SOURCE_ERROR_AUTH,
            False,
        ),
        (
            4,
            json.dumps({"Code": 30001, "Msg": "rate limited"}),
            "",
            SOURCE_ERROR_RATE_LIMITED,
            True,
        ),
        (
            5,
            json.dumps({"ok": False, "error": {"code": "TIMEOUT"}}),
            "",
            SOURCE_ERROR_TIMEOUT,
            True,
        ),
        (
            6,
            json.dumps({"Code": 50000, "Msg": "upstream error"}),
            "bad gateway",
            SOURCE_ERROR_UPSTREAM,
            True,
        ),
        (
            0,
            "not-valid-json",
            "",
            SOURCE_ERROR_UPSTREAM,
            True,
        ),
    ],
)
def test_zhihu_cli_adapter_error_classification(
    returncode: int,
    stdout: str,
    stderr: str,
    expected_code: str,
    expected_retryable: bool,
):
    adapter = ZhihuCLIAdapter(
        cli_cmd=["zhihu-cli"],
        runner=lambda *args, **kwargs: _completed(stdout, stderr, returncode),
    )
    with pytest.raises(SourceError) as exc_info:
        adapter.fetch_question_answers(
            "https://www.zhihu.com/question/555666",
            question_id="555666",
        )
    assert exc_info.value.code == expected_code
    assert exc_info.value.retryable is expected_retryable


def test_zhihu_cli_adapter_subprocess_timeout():
    def _timeout_runner(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=20.0)

    adapter = ZhihuCLIAdapter(cli_cmd=["zhihu-cli"], runner=_timeout_runner)
    with pytest.raises(SourceError) as exc_info:
        adapter.fetch_question_answers(
            "https://www.zhihu.com/question/555667",
            question_id="555667",
        )
    assert exc_info.value.code == SOURCE_ERROR_TIMEOUT
    assert exc_info.value.retryable is True


def test_source_service_caches_online_snapshot_in_sqlite(tmp_path: Path):
    repo = SQLiteRepository(tmp_path / "cache.db")
    calls: List[List[str]] = []

    def _fake_runner(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess:
        calls.append(list(cmd))
        payload: Dict[str, Any] = {
            "Code": 0,
            "Data": {
                "Question": {"Title": "加班补贴换调休合理吗？"},
                "Items": [
                    {
                        "ContentType": "answer",
                        "ContentToken": "a1",
                        "Url": "https://www.zhihu.com/question/888999/answer/a1",
                        "AuthorName": "测试员工",
                        "ContentText": "项目旺季加班的调休经常排不出来，年底还作废。",
                    }
                ],
            },
        }
        return _completed(stdout=json.dumps(payload, ensure_ascii=False))

    adapter = ZhihuCLIAdapter(cli_cmd=["zhihu-cli"], runner=_fake_runner)
    service = SourceService(store=repo, zhihu_adapter=adapter)

    first = service.load_question_url("https://www.zhihu.com/question/888999")
    assert first.source_mode == SOURCE_MODE_ZHIHU_ONLINE
    assert first.cache_hit is False
    assert first.question["title"] == "加班补贴换调休合理吗？"
    assert len(first.evidence) == 1
    assert len(calls) == 1
    assert "--question-url" in calls[0]

    # 二次加载同问题（即便带 answer 子路径）直接命中 SQLite 缓存，不重复扣额度
    second = service.load_question_url(
        "https://m.zhihu.com/question/888999/answer/a1?from=share"
    )
    assert second.cache_hit is True
    assert second.material_version == first.material_version
    assert second.evidence == first.evidence
    assert len(calls) == 1

    # 检查未泄漏环境变量或修改首演快照
    assert get_curated_debut_snapshot().material_version == CURATED_DEBUT_VERSION
    assert os.path.exists(repo.db_path)
