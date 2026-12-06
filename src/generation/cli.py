"""两幕生成与校验模块的本地命令行联调入口。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from generation.client import (
    DEFAULT_MAX_TOKENS,
    DEFAULT_TIMEOUT_SECONDS,
    THINKING_MODES,
    DeepSeekClient,
)
from generation.contracts import STATUS_ERROR, ProviderCallError
from generation.pipeline import generate_with_report
from generation.presets import PRESET_NAMES, get_preset_input
from generation.validators import validate_input_package, validate_output_contract


def _load_json_arg(path_str: str) -> Any:
    if path_str == "-":
        return json.load(sys.stdin)
    with Path(path_str).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m generation",
        description="《立场人生》两幕生成与契约校验命令行联调入口",
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--preset",
        choices=PRESET_NAMES,
        help="使用内置已核对输入材料包",
    )
    source_group.add_argument(
        "--input",
        help="读取自定义输入 JSON 文件路径（或 '-' 表示 stdin）",
    )
    parser.add_argument(
        "--reason",
        default=None,
        help="可选覆盖输入中的 vote.reason",
    )
    parser.add_argument(
        "--dump-input",
        action="store_true",
        help="只校验并打印规范化后的输入 JSON，不调用模型",
    )
    parser.add_argument(
        "--validate-output",
        default=None,
        help="只校验已保存的输出 JSON 文件是否满足 Version 1 契约，不调用模型",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"单次模型请求超时秒数（默认 {DEFAULT_TIMEOUT_SECONDS}）",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=DEFAULT_MAX_TOKENS,
        help=f"单次生成/复核 max_tokens 上限（默认 {DEFAULT_MAX_TOKENS}）",
    )
    parser.add_argument(
        "--thinking",
        choices=THINKING_MODES,
        default=None,
        help="覆盖 DEEPSEEK_THINKING 模式（DeepSeek 端点默认 low 轻思考以兼顾速度与结构稳定）",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=1,
        help="invalid_output 时最多额外重生成次数（默认 1）",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="可选将终态响应 JSON 写入指定文件",
    )
    parser.add_argument(
        "--json-only",
        action="store_true",
        help="仅输出终态 JSON（不在 stderr 打印摘要）",
    )
    return parser


def _resolve_payload(args: argparse.Namespace) -> Dict[str, Any]:
    if args.preset:
        payload = get_preset_input(args.preset)
    else:
        payload = _load_json_arg(args.input)
    if args.reason is not None and isinstance(payload, dict) and isinstance(payload.get("vote"), dict):
        payload["vote"]["reason"] = args.reason
    return payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    payload = _resolve_payload(args)

    if args.dump_input:
        normalized, errors = validate_input_package(payload)
        if errors or normalized is None:
            sys.stderr.write(f"输入校验失败：{'; '.join(errors)}\n")
            return 1
        print(json.dumps(normalized, ensure_ascii=False, indent=2))
        return 0

    if args.validate_output:
        normalized, input_errors = validate_input_package(payload)
        if input_errors or normalized is None:
            sys.stderr.write(f"输入校验失败：{'; '.join(input_errors)}\n")
            return 1
        output_data = _load_json_arg(args.validate_output)
        out_errors = validate_output_contract(output_data, normalized)
        if out_errors:
            sys.stderr.write(f"输出契约校验失败：{'; '.join(out_errors)}\n")
            return 1
        if not args.json_only:
            sys.stderr.write("输出契约与领域校验通过。\n")
        print(json.dumps(output_data, ensure_ascii=False, indent=2))
        return 0

    client: Optional[DeepSeekClient] = None
    try:
        client = DeepSeekClient.from_env(
            timeout=args.timeout,
            max_tokens=args.max_tokens,
            thinking=args.thinking,
        )
    except ProviderCallError:
        client = None

    report = generate_with_report(
        payload,
        client=client,
        max_invalid_output_retries=max(0, args.retries),
    )
    rendered = json.dumps(report.response, ensure_ascii=False, indent=2)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered + "\n", encoding="utf-8")

    if not args.json_only:
        t = report.telemetry
        sys.stderr.write(
            "[generation] "
            + json.dumps(t.to_dict(), ensure_ascii=False)
            + "\n"
        )

    print(rendered)
    return 1 if report.response.get("status") == STATUS_ERROR else 0
