#!/usr/bin/env python3
"""模型 6 用例验收：在线模型抽取 + 引擎筛选，逐条对照预期。

两套用例（区别很重要）：
- `eval/cases_holdout.json` —— **真正的留出集（holdout）**：6 条新句子，期望在任何
  抽取/模型调用之前手工写死；不用于本地规则调试。**有真实模型时用它做门槛评估**
  （≥5/6 且矛盾句零匹配）。
- `eval/cases.json` —— 开发用示例集：保留作本地规则基线与接口联调参考，
  不再作为模型门槛。

规则（不伪造结果）：
- 只有真实在线模型配置齐全（ZJ_MODEL_BASE_URL / ZJ_MODEL_NAME / ZJ_MODEL_API_KEY
  都非空，且没有 ZJ_MODEL_FAKE=1）才逐条调用 `model_client.extract` + `engine.filter_candidates`；
- 未配置 → 输出 `skipped_no_model`，只跑本地规则基线作参考，绝不记成模型通过；
- ZJ_MODEL_FAKE=1 → 输出 `skipped_fake_mode`（测试替身不算模型验证）；
- 调用失败会逐条记录错误，不把失败算通过。

输出：终端摘要 + `eval/model_report.json`

运行：
    cd project_J_背对背讲图/demo
    python3 eval/run_eval.py                    # 有模型时用 holdout 评门槛
    python3 eval/run_eval.py --model-set both   # 可选：dev + holdout 都调用模型
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.dirname(EVAL_DIR)
if DEMO_DIR not in sys.path:
    sys.path.insert(0, DEMO_DIR)

import engine  # noqa: E402
import model_client  # noqa: E402

DEV_PATH = os.path.join(EVAL_DIR, "cases.json")
HOLDOUT_PATH = os.path.join(EVAL_DIR, "cases_holdout.json")
REPORT_PATH = os.path.join(EVAL_DIR, "model_report.json")


# ---------------------------------------------------------------------------
# 用例加载与判定
# ---------------------------------------------------------------------------


def load_case_file(path, label):
    with open(path, "r", encoding="utf-8") as handle:
        document = json.load(handle)
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        raise SystemExit(f"{label}（{path}）里没有 cases 列表")
    return document, cases


def chart_labels(set_obj):
    return {chart["key"]: chart["reveal_label"] for chart in set_obj["charts"]}


def evaluate_expectation(set_obj, facts, unsupported, expect):
    """按用例的 expect 判定事实抽取 + 筛选结果，返回 (passed, actual)。"""
    all_keys = [chart["key"] for chart in set_obj["charts"]]
    labels = chart_labels(set_obj)
    if facts:
        filter_result = engine.filter_candidates(facts, set_obj)
        remaining = list(filter_result["remaining_keys"])
    else:
        # 与 app.py 的 unparsed 分支一致：没有可核对关系时两张都保留。
        remaining = list(all_keys)

    if not facts:
        status = "unparsed"
    elif not remaining:
        status = "zero"
    elif len(remaining) == 1:
        status = "unique"
    else:
        status = "ambiguous"

    ask = engine.build_ask(set_obj, remaining, followup_left=1) if (facts and remaining) else None
    actual = {
        "status": status,
        "remaining_keys": remaining,
        "remaining_labels": [labels[key] for key in remaining],
        "ask_question": ask["question"] if ask else None,
        "facts": [
            {"type": fact["type"], "params": fact["params"], "text": engine.describe_fact(fact)}
            for fact in facts
        ],
        "unsupported": list(unsupported),
    }

    kind = expect.get("kind")
    if kind == "keys":
        passed = bool(facts) and set(remaining) == set(expect.get("keys") or [])
    elif kind == "zero":
        passed = status == "zero"
    elif kind == "ask_or_unparsed":
        passed = status == "unparsed" or (status == "ambiguous" and ask is not None)
    else:
        raise ValueError(f"未知 expect.kind: {kind!r}")
    return passed, actual


def facts_for_local(text):
    extraction = engine.extract_facts(text)
    return extraction["facts"], extraction["unsupported"]


def model_environment():
    base_url = (os.environ.get("ZJ_MODEL_BASE_URL") or "").strip()
    model_name = (os.environ.get("ZJ_MODEL_NAME") or "").strip()
    api_key = (os.environ.get("ZJ_MODEL_API_KEY") or "").strip()
    fake_mode = (os.environ.get("ZJ_MODEL_FAKE") or "").strip() == "1"
    configured = bool(base_url and model_name and api_key)
    return {
        "base_url": base_url,
        "model_name": model_name,
        "api_key_present": bool(api_key),
        "fake_mode": fake_mode,
        "configured": configured,
    }


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 两套用例的执行
# ---------------------------------------------------------------------------


def run_baseline(cases):
    results = []
    passes = 0
    for case in cases:
        set_obj = engine.get_set(case["set_id"])
        if set_obj is None:
            raise SystemExit(f"未知套题 {case['set_id']}（case {case['id']}）")
        facts, unsupported = facts_for_local(case["text"])
        passed, actual = evaluate_expectation(set_obj, facts, unsupported, case["expect"])
        passes += 1 if passed else 0
        results.append({"id": case["id"], "passed": passed, "expected": case["expect"], "actual": actual})
    return passes, results


def run_model(cases):
    results = []
    errors = []
    for case in cases:
        set_obj = engine.get_set(case["set_id"])
        try:
            extracted = model_client.extract(case["text"])
        except model_client.ModelError as exc:
            errors.append({"id": case["id"], "error": str(exc)})
            results.append(
                {
                    "id": case["id"],
                    "passed": None,
                    "expected": case["expect"],
                    "error": str(exc),
                    "raw_model_json": None,
                }
            )
            continue
        passed, actual = evaluate_expectation(
            set_obj, extracted["facts"], extracted.get("unsupported", []), case["expect"]
        )
        results.append(
            {
                "id": case["id"],
                "passed": passed,
                "expected": case["expect"],
                "actual": actual,
                "raw_model_json": extracted.get("raw"),
            }
        )
    return results, errors


def merge_cases(cases, baseline_results, model_results, model_ran):
    baseline_by_id = {item["id"]: item for item in baseline_results}
    model_by_id = {item["id"]: item for item in model_results}
    merged = []
    for case in cases:
        merged.append(
            {
                "id": case["id"],
                "category": case["category"],
                "set_id": case["set_id"],
                "text": case["text"],
                "expected": case["expect"],
                "rationale": case.get("rationale", ""),
                "baseline_local_rules": baseline_by_id[case["id"]],
                "online_model": model_by_id.get(case["id"]) if model_ran else None,
            }
        )
    return merged


def build_cases_section(name, path, document, cases, baseline_results, model_results, model_ran):
    model_by_id = {item["id"]: item for item in model_results}
    baseline_by_id = {item["id"]: item for item in baseline_results}
    merged = []
    for case in cases:
        merged.append(
            {
                "id": case["id"],
                "category": case["category"],
                "set_id": case["set_id"],
                "text": case["text"],
                "expected": case["expect"],
                "rationale": case.get("rationale", ""),
                "baseline_local_rules": baseline_by_id[case["id"]],
                "online_model": model_by_id.get(case["id"]) if model_ran else None,
            }
        )
    baseline_passes = sum(1 for item in baseline_results if item["passed"])
    return {
        "name": name,
        "file": os.path.relpath(path, DEMO_DIR),
        "threshold": document.get("threshold"),
        "model_used": model_ran,
        "baseline_local_rules": {
            "passes": baseline_passes,
            "total": len(cases),
            "note": "本地规则基线仅供参考，不等于在线模型通过。",
        },
        "cases": merged,
    }


def main():
    parser = argparse.ArgumentParser(description="背对背讲图 · 模型 6 用例验收")
    parser.add_argument(
        "--model-set",
        choices=("holdout", "dev", "both"),
        default="holdout",
        help="有真实模型时调用哪套用例；默认 holdout（门槛只看 holdout）",
    )
    args = parser.parse_args()

    dev_doc, dev_cases = load_case_file(DEV_PATH, "开发用示例集")
    holdout_doc, holdout_cases = load_case_file(HOLDOUT_PATH, "留出集")

    env = model_environment()
    if env["fake_mode"]:
        model_status = "skipped_fake_mode"
        model_note = (
            "ZJ_MODEL_FAKE=1 只是隔离验收的测试替身，返回的是本地规则结果，"
            "不能算在线模型验收；本次不产出模型结论。"
        )
    elif not env["configured"]:
        model_status = "skipped_no_model"
        model_note = (
            "未同时配置 ZJ_MODEL_BASE_URL / ZJ_MODEL_NAME / ZJ_MODEL_API_KEY，"
            "本次只跑本地规则基线，不产出模型结论。"
        )
    else:
        model_status = "pending"
        model_note = "真实模型配置齐全，逐条调用 model_client.extract（门槛看 holdout）。"

    # ---- 本地规则基线：两套都跑，仅作参考 ----
    dev_baseline_passes, dev_baseline_results = run_baseline(dev_cases)
    holdout_baseline_passes, holdout_baseline_results = run_baseline(holdout_cases)

    # ---- 真实模型：默认真跑 holdout，dev 可选 ----
    dev_model_results, dev_model_errors = [], []
    holdout_model_results, holdout_model_errors = [], []
    dev_model_ran = False
    holdout_model_ran = False
    if model_status == "pending":
        if args.model_set in ("holdout", "both"):
            holdout_model_results, holdout_model_errors = run_model(holdout_cases)
            holdout_model_ran = True
        if args.model_set in ("dev", "both"):
            dev_model_results, dev_model_errors = run_model(dev_cases)
            dev_model_ran = True
        model_errors = holdout_model_errors + dev_model_errors
        if model_errors:
            model_status = "partial_error" if len(model_errors) < len(holdout_cases) + (
                len(dev_cases) if dev_model_ran else 0
            ) else "error"
        else:
            model_status = "verified"

    model_verified = model_status == "verified"
    holdout_threshold = holdout_doc.get("threshold") or {}
    holdout_passes = sum(1 for item in holdout_model_results if item["passed"] is True)
    contradiction_id = holdout_threshold.get("contradiction_case_id") or "holdout_contradiction_peak_week5"
    contradiction_result = next(
        (item for item in holdout_model_results if item["id"] == contradiction_id), None
    )
    min_pass = int(holdout_threshold.get("min_pass") or 5)
    holdout_total = len(holdout_cases)

    gate = {"evaluated": False, "passed": None, "model_passes": None, "detail": model_note}
    if model_verified and holdout_model_ran:
        contradiction_zero = bool(
            contradiction_result
            and contradiction_result.get("passed") is True
            and contradiction_result.get("actual", {}).get("status") == "zero"
        )
        gate_passed = holdout_passes >= min_pass and (
            contradiction_zero or not holdout_threshold.get("contradiction_must_be_zero", True)
        )
        gate = {
            "evaluated": True,
            "passed": gate_passed,
            "model_passes": f"{holdout_passes}/{holdout_total}",
            "contradiction_zero": contradiction_zero,
            "detail": (
                f"holdout 门槛 {min_pass}/{holdout_total} 且矛盾句零匹配；"
                f"实际 {holdout_passes}/{holdout_total}，"
                f"矛盾句{'零匹配' if contradiction_zero else '未零匹配'}"
            ),
        }
    elif model_status in ("partial_error", "error"):
        all_errors = holdout_model_errors + dev_model_errors
        gate = {
            "evaluated": True,
            "passed": False,
            "model_passes": f"{holdout_passes}/{holdout_total}",
            "contradiction_zero": None,
            "detail": "模型调用失败，不能算通过：" + "; ".join(
                f"{item['id']}: {item['error']}" for item in all_errors
            ),
        }

    dev_section = build_cases_section(
        "开发用示例集（不作为模型门槛）",
        DEV_PATH,
        dev_doc,
        dev_cases,
        dev_baseline_results,
        dev_model_results,
        dev_model_ran,
    )
    holdout_section = build_cases_section(
        "留出集（模型门槛）",
        HOLDOUT_PATH,
        holdout_doc,
        holdout_cases,
        holdout_baseline_results,
        holdout_model_results,
        holdout_model_ran,
    )

    report = {
        "generated_at": now_iso(),
        "script": "eval/run_eval.py",
        "case_sets": {
            "holdout": {
                "file": "eval/cases_holdout.json",
                "role": "模型门槛：6 条新句子，期望在任何抽取前手工写死；不用于本地规则调试。",
            },
            "dev": {
                "file": "eval/cases.json",
                "role": "开发用示例集：保留作本地规则基线与接口联调参考，不作为模型门槛。",
            },
        },
        "model": {
            "status": model_status,
            "verified": model_verified,
            "base_url_configured": bool(env["base_url"]),
            "model_name": env["model_name"] or None,
            "api_key_present": env["api_key_present"],
            "fake_mode": env["fake_mode"],
            "model_set_requested": args.model_set,
            "note": model_note,
            "errors": holdout_model_errors + dev_model_errors,
        },
        "gate": gate,
        "holdout": holdout_section,
        "dev_examples": dev_section,
        "unverified": [] if model_verified else [
            "在线模型抽取质量：本次没有可用真实模型结果，未验证（不得记为通过）。",
        ],
    }

    with open(REPORT_PATH, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    # ---- 终端摘要 ----
    print(f"模型 6 用例验收 · {now_iso()}")
    print(f"  model_status: {model_status}")
    print(f"  {model_note}")
    if model_verified and holdout_model_ran:
        for item in holdout_model_results:
            mark = "PASS" if item["passed"] else "FAIL"
            actual = item.get("actual") or {}
            print(
                f"  [holdout {mark}] {item['id']}: 期望 {item['expected']} → "
                f"实际 status={actual.get('status')} "
                f"remaining={actual.get('remaining_keys')} "
                f"labels={actual.get('remaining_labels')}"
                + ("" if item["passed"] else f"（原因：{item.get('error') or '未达预期'}）")
            )
        print(f"  holdout 门槛: {gate['detail']} → {'通过' if gate['passed'] else '未通过'}")
    else:
        print("  本次不产出模型结论（未验证）。")
        for item in holdout_model_errors + dev_model_errors:
            print(f"  [模型调用失败] {item['id']}: {item['error']}")
    print(
        f"本地规则基线（参考，不计模型通过）："
        f"holdout {holdout_baseline_passes}/{holdout_total}；dev {dev_baseline_passes}/{len(dev_cases)}"
    )
    for label, results in (("holdout", holdout_baseline_results), ("dev", dev_baseline_results)):
        for item in results:
            if not item["passed"]:
                actual = item["actual"]
                print(
                    f"  [{label} 基线未达预期] {item['id']}: 期望 {item['expected']} → "
                    f"实际 status={actual['status']} remaining={actual['remaining_keys']}"
                )
    print(f"报告已写入: {os.path.relpath(REPORT_PATH, DEMO_DIR)}")

    if model_status == "verified":
        return 0 if gate["passed"] else 1
    if model_status in ("error", "partial_error"):
        return 1
    return 0  # 未配置/假模式：没有模型结论可判定，不算失败


if __name__ == "__main__":
    sys.exit(main())
