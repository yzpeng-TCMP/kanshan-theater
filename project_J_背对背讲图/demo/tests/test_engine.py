"""背对背讲图 Demo · 引擎验收测试（Python 标准库 unittest，无第三方依赖）。

覆盖范围对应验收任务 1：
- 题库数据不变量（3 套 × 2 张 × 5 周 A/B 两组，同套只差 B 组数列，坐标合法）；
- `../试讲/复盘与核对.md` 的 8 句验收句逐句跑 extract_facts + filter_candidates，
  候选数依次 2,1,1,0 / 2,1,1,0，并核对唯一时留下的图形；
- 第三套题（降幅/差距）至少 2/1/1/0 四个例子；
- evaluate_fact 的周次/读数证据与 first_lead_week 错误周次的 fail_why；
- build_ask：题型匹配、选项补句可收敛、followup_left=0 返回 None；
- build_zero_reason：零匹配时每条被排除关系都有两张图的反证；
- manual_catalog / quick_manual_catalog 的 fact 均可被 normalize_fact 接受；
- parse_model_facts：合法 JSON 归一化、不支持 type 进 unsupported、quote 不在原文不保留；
- 隔离单测：build_llm_messages 与目标/顺序无关，不含标签、"target"、两组数列。

运行：
    cd project_J_背对背讲图/demo
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import inspect
import json
import os

import sys
import unittest

DEMO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if DEMO_DIR not in sys.path:
    sys.path.insert(0, DEMO_DIR)

import engine  # noqa: E402  （路径在上方注入）

# 数据里三套题的 id / family 与题名（同时被 app.py 的演示脚本硬编码引用）。
EXPECTED_SETS = {
    "trend_cross": ("crossing", 1, "晚反超", "早反超"),
    "peak_order": ("peak", 2, "B 晚达峰", "B 早达峰"),
    "delta_size": ("delta", 3, "A 降幅更大", "B 降幅更大"),
}

# 揭晓标签只应出现在 /api/reveal 中；其他响应/模型消息不得出现。
REVEAL_LABELS = [
    "晚反超",
    "早反超",
    "B 晚达峰",
    "B 早达峰",
    "A 降幅更大",
    "B 降幅更大",
]

# 复盘与核对.md「让另一个人当裁判」表的 8 句，前 4 句第 1 套题、后 4 句第 2 套题。
ACCEPTANCE_CASES = [
    ("trend_cross", "两组每周都比上周多做了题。", 2, None),
    ("trend_cross", "A 到第 4 周才第一次超过 B。", 1, "晚反超"),
    ("trend_cross", "A 第 3 周就首次领先。", 1, "早反超"),
    ("trend_cross", "A 从第 1 周起就一直领先。", 0, None),
    ("peak_order", "两组都先升后降。", 2, None),
    ("peak_order", "B 比 A 晚一周到顶。", 1, "B 晚达峰"),
    ("peak_order", "B 比 A 早一周到顶。", 1, "B 早达峰"),
    ("peak_order", "两组最高值出现在同一周。", 0, None),
]

# 第三套题（降幅/差距）的 2/1/1/0 对照 + 两条差距走向的补充。
DELTA_CASES = [
    ("两组整体都在下降。", 2, None),
    ("A 的降幅比 B 大。", 1, "A 降幅更大"),
    ("B 的降幅比 A 大。", 1, "B 降幅更大"),
    ("两组整体都在上升。", 0, None),
]

DELTA_GAP_CASES = [
    ("两组的差距在扩大。", 1, "B 降幅更大"),
    ("两组的差距在缩小。", 1, "A 降幅更大"),
]


def series_serializations(series):
    """同一组数列在 JSON/文本里可能出现的几种写法，用于泄漏扫描。"""
    values = [int(v) for v in series]
    return [
        json.dumps(values),
        json.dumps(values, separators=(",", ":")),
        ",".join(str(v) for v in values),
        ", ".join(str(v) for v in values),
        " → ".join(str(v) for v in values),
        "、".join(str(v) for v in values),
    ]


class EngineTestCase(unittest.TestCase):
    """公共辅助：取套题、跑抽取+筛选、把候选 key 换成揭晓标签。"""

    def set_obj(self, set_id):
        set_obj = engine.get_set(set_id)
        self.assertIsNotNone(set_obj, f"题库里没有套题 {set_id}")
        return set_obj

    def filter_text(self, set_id, text):
        """返回 (套题对象, 抽取结果, 筛选结果)。"""
        set_obj = self.set_obj(set_id)
        extraction = engine.extract_facts(text)
        filter_result = engine.filter_candidates(extraction["facts"], set_obj)
        return set_obj, extraction, filter_result

    def labels_of(self, set_obj, keys):
        labels = []
        for key in keys:
            chart = engine.chart_by_key(set_obj, key)
            self.assertIsNotNone(chart, f"套题 {set_obj['id']} 没有图 {key}")
            labels.append(chart["reveal_label"])
        return labels

    def assert_remaining(self, set_id, text, expected_count, expected_label=None):
        set_obj, extraction, filter_result = self.filter_text(set_id, text)
        remaining = filter_result["remaining_keys"]
        self.assertTrue(
            extraction["facts"],
            f"{text!r} 至少应被本地规则抽出一条 fact，否则 remaining 无意义；"
            f"unsupported={extraction['unsupported']}",
        )
        self.assertEqual(
            len(remaining),
            expected_count,
            f"{text!r}（{set_id}）应留 {expected_count} 张，实际 {remaining}",
        )
        self.assertLessEqual(set(remaining), {"A", "B"})
        if expected_label is not None:
            self.assertEqual(
                self.labels_of(set_obj, remaining),
                [expected_label],
                f"{text!r}（{set_id}）唯一应留下 {expected_label}，实际 {remaining}",
            )
        if expected_count == 2:
            self.assertEqual(sorted(remaining), ["A", "B"])
        return set_obj, extraction, filter_result


class DataInvariantsTest(EngineTestCase):
    """题库数据不变量（验收任务 1 第一项）。"""

    def test_three_sets_with_expected_ids_and_families(self):
        data = engine.load_data()
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(len(data["sets"]), 3)
        by_id = {s["id"]: s for s in data["sets"]}
        self.assertEqual(set(by_id), set(EXPECTED_SETS))
        for set_id, (family, index, label_a, label_b) in EXPECTED_SETS.items():
            entry = by_id[set_id]
            self.assertEqual(entry["family"], family)
            self.assertEqual(entry["index"], index)
            chart_labels = {c["key"]: c["reveal_label"] for c in entry["charts"]}
            self.assertEqual(chart_labels, {"A": label_a, "B": label_b})

    def test_each_set_has_two_charts_of_five_weeks_two_groups(self):
        data = engine.load_data()
        self.assertEqual(len(data["weeks"]), 5)
        self.assertEqual(len(set(data["weeks"])), 5)
        self.assertGreater(data["y_max"], 0)
        self.assertTrue(data["title"].strip())
        self.assertTrue(data["unit"].strip())
        for set_obj in data["sets"]:
            with self.subTest(set=set_obj["id"]):
                self.assertEqual(len(set_obj["charts"]), 2)
                self.assertEqual([c["key"] for c in set_obj["charts"]], ["A", "B"])
                for chart in set_obj["charts"]:
                    self.assertEqual(set(chart["series"]), {"A", "B"})
                    for group in ("A", "B"):
                        values = chart["series"][group]
                        self.assertEqual(len(values), len(data["weeks"]))
                        for value in values:
                            self.assertIsInstance(value, int)
                            self.assertGreaterEqual(value, 0)
                            self.assertLessEqual(value, data["y_max"])

    def test_paper_card_sets_differ_only_in_b_series(self):
        """第 1、2 套（试讲纸质图卡）同套两张图只差 B 组数列。

        注：任务书写的「同套两图只差 B 组数列」与第 3 套的设计不一致。
        `CONTEXT_COLD.md` §3 明确第 3 套是新增题，A 组数列也按降幅设计成不同
        （12→4 与 12→8），否则无法区分「A 降幅更大 / B 降幅更大」。
        因此这里只对第 1、2 套断言该不变量；第 3 套用
        `test_delta_set_series_match_documented_design` 单独锁定设计值。
        """
        for set_id in ("trend_cross", "peak_order"):
            set_obj = self.set_obj(set_id)
            with self.subTest(set=set_id):
                first, second = set_obj["charts"]
                self.assertEqual(first["series"]["A"], second["series"]["A"])
                self.assertNotEqual(
                    first["series"]["B"],
                    second["series"]["B"],
                    "同套两张图必须只差 B 组数列，否则题目无区分度",
                )

    def test_delta_set_series_match_documented_design(self):
        """第 3 套数列与 CONTEXT_COLD §3 的设计表逐项一致（允许 A 组不同）。"""
        expected = {
            "A": {"A": [12, 10, 8, 6, 4], "B": [7, 7, 5, 4, 3]},
            "B": {"A": [12, 11, 10, 9, 8], "B": [7, 5, 3, 2, 1]},
        }
        set_obj = self.set_obj("delta_size")
        actual = {chart["key"]: chart["series"] for chart in set_obj["charts"]}
        for key in ("A", "B"):
            self.assertEqual(actual[key]["A"], expected[key]["A"])
            self.assertEqual(actual[key]["B"], expected[key]["B"])
        # 设计约束：两图都整体下降；3-A 降幅 A>B、差距缩小、B 第 2 周持平；
        # 3-B 降幅 B>A、差距扩大。
        def holds(fact, key):
            return engine.evaluate_fact(fact, actual[key])["holds"]

        self.assertTrue(holds(engine.make_fact("trend", {"groups": "both", "direction": "down"}), "A"))
        self.assertTrue(holds(engine.make_fact("trend", {"groups": "both", "direction": "down"}), "B"))
        self.assertTrue(holds(engine.make_fact("change_compare", {"more": "A", "direction": "down"}), "A"))
        self.assertFalse(holds(engine.make_fact("change_compare", {"more": "A", "direction": "down"}), "B"))
        self.assertTrue(holds(engine.make_fact("change_compare", {"more": "B", "direction": "down"}), "B"))
        self.assertFalse(holds(engine.make_fact("change_compare", {"more": "B", "direction": "down"}), "A"))
        self.assertTrue(holds(engine.make_fact("gap_trend", {"direction": "narrower"}), "A"))
        self.assertTrue(holds(engine.make_fact("gap_trend", {"direction": "wider"}), "B"))
        self.assertTrue(holds(engine.make_fact("flat_week", {"group": "B", "week": 2}), "A"))
        self.assertFalse(holds(engine.make_fact("flat_week", {"group": "B", "week": 2}), "B"))

    def test_public_metadata_does_not_leak_reveal_labels(self):
        self.assertEqual(
            {tuple(sorted(entry)) for entry in engine.list_sets()},
            {("family", "id", "index")},
        )
        dump = json.dumps(engine.list_sets(), ensure_ascii=False)
        for set_obj in engine.load_data()["sets"]:
            set_obj_public = engine.set_public_meta(set_obj)
            self.assertEqual(
                set(set_obj_public),
                {"set_id", "set_index", "title", "unit", "weeks", "y_max", "family"},
            )
            dump += json.dumps(set_obj_public, ensure_ascii=False)
        for label in REVEAL_LABELS:
            self.assertNotIn(label, dump, "公开元数据里不能出现揭晓标签")
        self.assertNotIn("reveal_label", dump)
        self.assertNotIn("target", dump.lower())


class AcceptanceSentencesTest(EngineTestCase):
    """复盘与核对.md 的 8 句验收句：候选数 2,1,1,0 / 2,1,1,0。"""

    def test_candidate_counts_are_2_1_1_0_twice(self):
        counts = []
        for set_id, text, expected_count, _ in ACCEPTANCE_CASES:
            with self.subTest(set=set_id, text=text):
                self.assert_remaining(set_id, text, expected_count)
                counts.append(len(self.filter_text(set_id, text)[2]["remaining_keys"]))
        self.assertEqual(counts[:4], [2, 1, 1, 0], "第 1 套题 4 句应依次留 2,1,1,0 张")
        self.assertEqual(counts[4:], [2, 1, 1, 0], "第 2 套题 4 句应依次留 2,1,1,0 张")

    def test_unique_survivors_are_the_expected_charts(self):
        expected = {
            "A 到第 4 周才第一次超过 B。": "晚反超",
            "A 第 3 周就首次领先。": "早反超",
            "B 比 A 晚一周到顶。": "B 晚达峰",
            "B 比 A 早一周到顶。": "B 早达峰",
        }
        for set_id, text, expected_count, expected_label in ACCEPTANCE_CASES:
            if expected_label is None:
                continue
            with self.subTest(set=set_id, text=text):
                self.assertIn(text, expected)
                self.assertEqual(expected[text], expected_label)
                self.assert_remaining(set_id, text, expected_count, expected_label)

    def test_zero_cases_really_have_facts(self):
        """零匹配不能来自「没听懂」：这两句都应先抽成 fact 再被两张图共同证伪。"""
        for set_id, text, expected_count, _ in ACCEPTANCE_CASES:
            if expected_count != 0:
                continue
            with self.subTest(set=set_id, text=text):
                set_obj, extraction, filter_result = self.filter_text(set_id, text)
                self.assertTrue(extraction["facts"])
                self.assertEqual(filter_result["remaining_keys"], [])
                zero_reason = engine.build_zero_reason(extraction["facts"], filter_result)
                self.assertIsNotNone(zero_reason)


class ThirdSetDeltaTest(EngineTestCase):
    """第三套题（降幅/差距）的 2/1/1/0 对照。"""

    def test_delta_candidate_counts_are_2_1_1_0(self):
        counts = []
        for text, expected_count, expected_label in DELTA_CASES:
            with self.subTest(text=text):
                self.assert_remaining("delta_size", text, expected_count, expected_label)
                counts.append(len(self.filter_text("delta_size", text)[2]["remaining_keys"]))
        self.assertEqual(counts, [2, 1, 1, 0])

    def test_delta_gap_direction_distinguishes_charts(self):
        for text, expected_count, expected_label in DELTA_GAP_CASES:
            with self.subTest(text=text):
                self.assert_remaining("delta_size", text, expected_count, expected_label)


class EvidenceTest(EngineTestCase):
    """evaluate_fact 的证据必须落到可核对的周次与读数。"""

    def sample_facts_by_family(self):
        make = engine.make_fact
        return {
            "crossing": [
                make("trend", {"groups": "both", "direction": "up"}),
                make("weekly_trend", {"groups": "both", "direction": "up"}),
                make("start_lead", {"group": "A"}),
                make("always_lead", {"group": "B"}),
                make("first_lead_week", {"group": "A", "week": 3}),
                make("first_lead_week", {"group": "B", "week": 2}),
            ],
            "peak": [
                make("trend", {"groups": "A", "direction": "up"}),
                make("shape", {"groups": "both", "shape": "rise_then_fall"}),
                make("peak_week", {"group": "A", "week": 4}),
                make("peak_order", {"earlier": "A"}),
                make("peak_order", {"earlier": "B"}),
                make("peak_same", {}),
            ],
            "delta": [
                make("trend", {"groups": "both", "direction": "down"}),
                make("change_compare", {"more": "A", "direction": "down"}),
                make("change_compare", {"more": "same", "direction": "down"}),
                make("gap_trend", {"direction": "wider"}),
                make("gap_trend", {"direction": "narrower"}),
                make("flat_week", {"group": "A", "week": 3}),
            ],
        }

    def test_every_fact_has_weeks_and_readings(self):
        for family, facts in self.sample_facts_by_family().items():
            set_obj = self.set_obj({v[0]: k for k, v in EXPECTED_SETS.items()}[family])
            for fact in facts:
                self.assertIsNotNone(fact, "示例 fact 本身必须能通过 normalize_fact")
                for chart in set_obj["charts"]:
                    with self.subTest(set=set_obj["id"], chart=chart["key"], fact=fact["type"]):
                        evaluation = engine.evaluate_fact(fact, chart["series"])
                        self.assertIsInstance(evaluation["holds"], bool)
                        self.assertTrue(evaluation["evidence"], "证据不能为空")
                        evidence = evaluation["evidence"][0]
                        self.assertTrue(evidence["weeks"], "证据必须给出可核对的周次")
                        self.assertTrue(
                            all(isinstance(w, int) and 1 <= w <= 5 for w in evidence["weeks"]),
                            f"周次必须落在 1–5 周：{evidence['weeks']}",
                        )
                        self.assertRegex(evidence["readings"], r"\d", "读数必须含具体数值")
                        self.assertTrue(evidence["why"].strip(), "证据必须说明为什么成立/不成立")
                        if evaluation["holds"]:
                            self.assertIsNone(evaluation["fail_why"])
                        else:
                            self.assertTrue(
                                evaluation["fail_why"],
                                "不成立时必须给出 fail_why，供页面显示排除理由",
                            )

    def test_first_lead_week_correct_week_holds_with_week_evidence(self):
        set_obj = self.set_obj("trend_cross")
        chart_a = engine.chart_by_key(set_obj, "A")  # 晚反超：A 第 4 周首次超过 B
        fact = engine.make_fact("first_lead_week", {"group": "A", "week": 4})
        evaluation = engine.evaluate_fact(fact, chart_a["series"])
        self.assertTrue(evaluation["holds"])
        self.assertIsNone(evaluation["fail_why"])
        evidence = evaluation["evidence"][0]
        self.assertEqual(evidence["weeks"], [4])
        self.assertRegex(evidence["readings"], r"第\s*4\s*周")
        self.assertIn("10", evidence["readings"])
        self.assertIn("9", evidence["readings"])

    def test_first_lead_week_wrong_week_has_explainable_fail_why(self):
        set_obj = self.set_obj("trend_cross")
        chart_a = engine.chart_by_key(set_obj, "A")  # A 实际首次领先在第 4 周
        fact = engine.make_fact("first_lead_week", {"group": "A", "week": 5})
        evaluation = engine.evaluate_fact(fact, chart_a["series"])
        self.assertFalse(evaluation["holds"])
        fail_why = evaluation["fail_why"] or ""
        self.assertRegex(fail_why, r"第\s*4\s*周", "错误周次的 fail_why 要指出实际周次")
        self.assertTrue(evaluation["evidence"][0]["readings"].strip())
        self.assertIn(4, evaluation["evidence"][0]["weeks"])
        self.assertIn(5, evaluation["evidence"][0]["weeks"])


class AskTest(EngineTestCase):
    """追问：题型匹配、选项补句可收敛、边界返回 None。"""

    # 一句能留下两张候选的讲稿（各题型各一句）。
    AMBIGUOUS_BASE = {
        "trend_cross": "两组每周都比上周多做了题。",
        "peak_order": "两组都先升后降。",
        "delta_size": "两组整体都在下降。",
    }

    # 追问/追问选项应体现的题型关键词（任一命中即可）。
    FAMILY_KEYWORDS = {
        "crossing": ("第一次超过", "第 1 周哪一组更高", "一直领先"),
        "peak": ("更早达到最高值", "最高值出现在第几周"),
        "delta": ("下降幅度更大", "差距"),
    }

    def test_ask_matches_family_and_option_sentences_converge(self):
        for set_id, text in self.AMBIGUOUS_BASE.items():
            with self.subTest(set=set_id, text=text):
                set_obj, extraction, filter_result = self.filter_text(set_id, text)
                remaining = filter_result["remaining_keys"]
                self.assertEqual(len(remaining), 2, f"基准句应留下两张候选，实际 {remaining}")
                ask = engine.build_ask(set_obj, remaining, followup_left=1)
                self.assertIsNotNone(ask, f"{set_id} 剩两张时应生成追问")
                self.assertIn(ask["fact"]["type"], engine.FAMILY_TYPES[set_obj["family"]])
                self.assertTrue(ask["question"].strip())
                self.assertTrue(ask["basis"].strip())
                self.assertEqual(ask["followup_left"], 1)
                self.assertGreaterEqual(len(ask["options"]), 2)
                hits = [kw for kw in self.FAMILY_KEYWORDS[set_obj["family"]] if kw in ask["question"]]
                self.assertTrue(hits, f"{set_id} 追问应体现题型：{ask['question']}")

                converged_keys = []
                for option in ask["options"]:
                    self.assertTrue(option["label"].strip())
                    self.assertTrue(option["sentence"].strip())
                    self.assertTrue(option["sentence"].endswith("。"))
                    new_text = text + " " + option["sentence"]
                    extraction_after = engine.extract_facts(new_text)
                    self.assertTrue(
                        extraction_after["facts"],
                        f"补句 {option['sentence']!r} 应能被重新解析成 fact",
                    )
                    filter_after = engine.filter_candidates(extraction_after["facts"], set_obj)
                    remaining_after = filter_after["remaining_keys"]
                    self.assertEqual(
                        len(remaining_after),
                        1,
                        f"补句 {option['sentence']!r} 后应收敛到唯一，实际 {remaining_after}",
                    )
                    converged_keys.append(remaining_after[0])
                self.assertEqual(
                    len(set(converged_keys)),
                    len(converged_keys),
                    "不同选项应收敛到不同图形，否则无法区分",
                )

    def test_ask_returns_none_when_not_applicable(self):
        set_obj = self.set_obj("trend_cross")
        self.assertIsNone(
            engine.build_ask(set_obj, ["A", "B"], followup_left=0),
            "追问机会用完时必须返回 None",
        )
        self.assertIsNone(engine.build_ask(set_obj, ["A"], followup_left=1))
        self.assertIsNone(engine.build_ask(set_obj, [], followup_left=1))


class ZeroReasonTest(EngineTestCase):
    """零匹配解释：每条被排除关系都要有每张图的反证。"""

    def test_each_excluded_relation_has_counterevidence_on_both_charts(self):
        set_obj, extraction, filter_result = self.filter_text(
            "trend_cross", "A 从第 1 周起就一直领先。"
        )
        self.assertEqual(filter_result["remaining_keys"], [])
        zero_reason = engine.build_zero_reason(extraction["facts"], filter_result)
        self.assertIsNotNone(zero_reason)
        self.assertTrue(zero_reason["summary"].strip())
        self.assertTrue(zero_reason["hint"].strip())
        self.assertTrue(zero_reason["facts"], "零匹配时应列出冲突关系")
        chart_keys = {c["key"] for c in set_obj["charts"]}
        for conflict in zero_reason["facts"]:
            with self.subTest(conflict=conflict["text"]):
                by_text = [f for f in extraction["facts"] if engine.describe_fact(f) == conflict["text"]]
                self.assertEqual(len(by_text), 1, "冲突关系必须能对应回原始 fact")
                per_candidate = conflict["per_candidate"]
                self.assertEqual({p["key"] for p in per_candidate}, chart_keys)
                self.assertEqual(len(per_candidate), 2)
                self.assertEqual(conflict["quote"], by_text[0].get("quote", ""))
                for evidence in per_candidate:
                    self.assertTrue(evidence["fail_why"], "每张图都要给出反证说明")
                    self.assertIsInstance(evidence["weeks"], list)
                    self.assertTrue(
                        all(isinstance(w, int) and 1 <= w <= 5 for w in evidence["weeks"]),
                        f"反证周次非法：{evidence['weeks']}",
                    )
                    chart = engine.chart_by_key(set_obj, evidence["key"])
                    self.assertFalse(
                        engine.evaluate_fact(by_text[0], chart["series"])["holds"],
                        "被列为反证的图，该关系必须确实不成立",
                    )

    def test_only_relations_failing_on_every_chart_are_listed(self):
        """能在一张图上成立的关系不是冲突项，不应写进 zero_reason。"""
        set_obj, extraction, filter_result = self.filter_text(
            "trend_cross", "两组每周都比上周多做了题。A 从第 1 周起就一直领先。"
        )
        self.assertEqual(filter_result["remaining_keys"], [])
        zero_reason = engine.build_zero_reason(extraction["facts"], filter_result)
        self.assertIsNotNone(zero_reason)
        texts = [entry["text"] for entry in zero_reason["facts"]]
        always_lead = engine.make_fact("always_lead", {"group": "A"})
        self.assertEqual(texts, [engine.describe_fact(always_lead)])
        # 每组反证也要有周次/读数
        per = zero_reason["facts"][0]["per_candidate"]
        self.assertEqual(len(per), 2)
        for evidence in per:
            self.assertRegex(evidence["fail_why"], r"第\s*1\s*周")

    def test_zero_reason_is_none_when_some_candidate_survives(self):
        set_obj, extraction, filter_result = self.filter_text(
            "trend_cross", "两组每周都比上周多做了题。"
        )
        self.assertEqual(len(filter_result["remaining_keys"]), 2)
        self.assertIsNone(engine.build_zero_reason(extraction["facts"], filter_result))

    def test_multiple_conflicts_are_all_explained(self):
        set_obj, extraction, filter_result = self.filter_text(
            "peak_order", "A 从第 1 周起就一直领先。两组最高值出现在同一周。"
        )
        self.assertEqual(filter_result["remaining_keys"], [])
        zero_reason = engine.build_zero_reason(extraction["facts"], filter_result)
        self.assertIsNotNone(zero_reason)
        self.assertEqual(len(zero_reason["facts"]), 2)
        for entry in zero_reason["facts"]:
            self.assertEqual(len(entry["per_candidate"]), 2)
            for evidence in entry["per_candidate"]:
                self.assertTrue(evidence["fail_why"])


class ManualCatalogTest(EngineTestCase):
    """手动模式关系表：所有 fact 必须能被 normalize_fact 接受且与题型相关。"""

    def test_manual_catalog_facts_are_valid(self):
        for set_obj in engine.load_data()["sets"]:
            family = set_obj["family"]
            catalog = engine.manual_catalog(set_obj)
            with self.subTest(set=set_obj["id"]):
                self.assertTrue(catalog, "手动关系表不能为空")
                seen = 0
                for group in catalog:
                    self.assertTrue(group["title"].strip())
                    self.assertTrue(group["options"], f"{group['title']} 不能是空分组")
                    for option in group["options"]:
                        self.assertEqual(set(option), {"id", "label", "fact"})
                        fact = option["fact"]
                        normalized = engine.normalize_fact(fact["type"], fact["params"])
                        self.assertIsNotNone(
                            normalized,
                            f"{set_obj['id']} 手动关系 {fact} 无法通过 normalize_fact",
                        )
                        self.assertEqual(normalized, fact)
                        self.assertEqual(option["id"], engine.fact_key(fact))
                        self.assertEqual(option["label"], engine.describe_fact(fact))
                        self.assertIn(fact["type"], engine.FAMILY_TYPES[family])
                        seen += 1
                self.assertGreater(seen, 0)

    def test_quick_manual_catalog_facts_are_valid(self):
        for set_obj in engine.load_data()["sets"]:
            with self.subTest(set=set_obj["id"]):
                quick = engine.quick_manual_catalog(set_obj)
                self.assertEqual(len(quick), 4)
                for option in quick:
                    self.assertEqual(set(option), {"id", "label", "fact"})
                    fact = option["fact"]
                    self.assertIsNotNone(engine.normalize_fact(fact["type"], fact["params"]))
                    self.assertEqual(option["id"], engine.fact_key(fact))
                    self.assertEqual(option["label"], engine.describe_fact(fact))
                    self.assertIn(fact["type"], engine.FAMILY_TYPES[set_obj["family"]])

    def test_catalogs_do_not_contain_reveal_labels(self):
        dump = []
        for set_obj in engine.load_data()["sets"]:
            dump.append(json.dumps(engine.manual_catalog(set_obj), ensure_ascii=False))
            dump.append(json.dumps(engine.quick_manual_catalog(set_obj), ensure_ascii=False))
        text = "\n".join(dump)
        for label in REVEAL_LABELS:
            self.assertNotIn(label, text, "手动关系表不能泄露揭晓标签")
        self.assertNotIn("target", text.lower())


class ParseModelFactsTest(EngineTestCase):
    """在线模型返回值的归一化与拒收规则。"""

    def test_legal_json_is_normalized(self):
        source = "A 到第 4 周才第一次超过 B。"
        model_json = {
            "facts": [
                {"type": "first_lead_week", "params": {"group": "A", "week": 4}, "quote": "A 到第 4 周"},
                {"type": "weekly_trend", "params": {"groups": "both", "direction": "up"}},
            ],
            "unsupported": ["有点含糊的一句"],
        }
        parsed = engine.parse_model_facts(model_json, source)
        self.assertEqual(
            parsed["facts"],
            [
                {"type": "first_lead_week", "params": {"group": "A", "week": 4}, "quote": "A 到第 4 周"},
                {"type": "weekly_trend", "params": {"groups": "both", "direction": "up"}},
            ],
        )
        self.assertEqual(parsed["unsupported"], ["有点含糊的一句"])
        self.assertEqual(parsed["clauses"], [])

    def test_unsupported_type_goes_to_unsupported(self):
        source = "A 到第 4 周才第一次超过 B。"
        parsed = engine.parse_model_facts(
            {"facts": [{"type": "future_relation", "params": {"x": 1}, "quote": "A"}]}, source
        )
        self.assertEqual(parsed["facts"], [])
        self.assertTrue(
            any("future_relation" in item for item in parsed["unsupported"]),
            f"不支持的 type 必须进 unsupported：{parsed['unsupported']}",
        )

    def test_invalid_params_go_to_unsupported(self):
        source = "A 到第 4 周才第一次超过 B。"
        parsed = engine.parse_model_facts(
            {
                "facts": [
                    {"type": "peak_week", "params": {"group": "A", "week": 9}},
                    {"type": "first_lead_week", "params": {"group": "A"}},
                ]
            },
            source,
        )
        self.assertEqual(parsed["facts"], [])
        self.assertGreaterEqual(len(parsed["unsupported"]), 2)

    def test_quote_outside_source_text_is_dropped(self):
        source = "两组每周都比上周多做了题。"
        parsed = engine.parse_model_facts(
            {
                "facts": [
                    {
                        "type": "weekly_trend",
                        "params": {"groups": "both", "direction": "up"},
                        "quote": "这句话根本不在讲稿里",
                    }
                ]
            },
            source,
        )
        self.assertEqual(len(parsed["facts"]), 1)
        self.assertNotIn("quote", parsed["facts"][0], "quote 不来自原文时不得保留")

    def test_duplicate_facts_are_merged(self):
        source = "两组每周都比上周多做了题。"
        parsed = engine.parse_model_facts(
            {
                "facts": [
                    {
                        "type": "weekly_trend",
                        "params": {"groups": "both", "direction": "up"},
                        "quote": "两组每周",
                    },
                    {
                        "type": "weekly_trend",
                        "params": {"groups": "both", "direction": "up"},
                        "quote": "多做了题",
                    },
                ]
            },
            source,
        )
        self.assertEqual(len(parsed["facts"]), 1)

    def test_empty_or_invalid_model_json(self):
        source = "A 到第 4 周才第一次超过 B。"
        for payload in ({}, {"facts": None}, {"facts": "不是列表"}):
            parsed = engine.parse_model_facts(payload, source)
            self.assertEqual(parsed["facts"], [])
            self.assertIn(source, parsed["unsupported"])

    def test_non_dict_entries_are_skipped(self):
        source = "A 到第 4 周才第一次超过 B。"
        parsed = engine.parse_model_facts({"facts": ["junk", 42, None]}, source)
        self.assertEqual(parsed["facts"], [])


class IsolationMessagesTest(EngineTestCase):
    """隔离单测：构造模型消息的输入只有讲稿。

    对应产品交接页「隔离验收」：同一句讲稿在目标 A/B × 顺序两种下，
    送往模型的 messages 必须逐字相同，且不含任何答案/图表信息。
    """

    TEXT = "两组每周都比上周多做了题。A 到第 4 周才第一次超过 B。"

    def four_constructions(self):
        """模拟「目标图 A/B × 候选顺序 AB/BA」四种服务端构造。"""
        messages = []
        for _target in ("A", "B"):
            for _order in (["A", "B"], ["B", "A"]):
                messages.append(engine.build_llm_messages(self.TEXT))
        return messages

    def test_four_constructions_are_identical(self):
        messages = self.four_constructions()
        self.assertEqual(len(messages), 4)
        for other in messages[1:]:
            self.assertEqual(messages[0], other)
        self.assertEqual(messages[0], engine.build_llm_messages(self.TEXT))

    def test_builder_takes_only_text(self):
        signature = inspect.signature(engine.build_llm_messages)
        self.assertEqual(list(signature.parameters), ["text"])

    def test_messages_have_fixed_roles_and_only_the_script(self):
        messages = engine.build_llm_messages(self.TEXT)
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertEqual(messages[0]["content"], engine.EXTRACTION_SYSTEM_PROMPT)
        self.assertEqual(messages[1]["content"], "讲者原话：" + self.TEXT)

    def test_messages_contain_no_target_labels(self):
        dump = json.dumps(self.four_constructions(), ensure_ascii=False)
        for label in REVEAL_LABELS:
            self.assertNotIn(label, dump, f"模型消息里不能出现揭晓标签 {label}")
        self.assertNotIn("target", dump.lower(), "模型消息里不能出现 target 字段/字样")
        self.assertNotIn("目标", dump, "模型消息里不能出现「目标」字样")
        self.assertNotIn('"slot"', dump)
        for slot in ("甲", "乙"):
            self.assertNotIn(slot, dump)

    def test_messages_contain_no_chart_series(self):
        dump = json.dumps(self.four_constructions(), ensure_ascii=False)
        for set_obj in engine.load_data()["sets"]:
            for chart in set_obj["charts"]:
                for group in ("A", "B"):
                    for text in series_serializations(chart["series"][group]):
                        self.assertNotIn(
                            text,
                            dump,
                            f"{set_obj['id']}/{chart['key']}/{group} 的数列串 {text!r} 泄漏进模型消息",
                        )


class PeakOrderEqualWeekRegressionTest(unittest.TestCase):
    """回归用例：peak_order 的「严格早」语义（验收期间发现，Lead 已修复）。

    验收时发现的 bug：两组**同一周达峰**时，`peak_order` 的 holds 判错。
    例如 trend_cross 两张图的 A、B 峰值都在第 5 周，
    `engine.evaluate_fact(make_fact("peak_order", {"earlier": "B"}), series)`
    曾返回 holds=True，evidence 的 why 还写「B 组更早」；
    按 engine.py 顶部 schema 注释、RELATION_SCHEMA_TEXT 与模型提示词
    （「哪组更早达到最高值（严格早）」），两组同周达峰时两侧都应判 False。

    原始复现（修复前，trend_cross 一局）：
        POST /api/analyze {"text":"B 比 A 早达峰。","mode":"local"}
        修复前：status=ambiguous、remaining=["甲","乙"]（两张都被误判为成立）
        期望：  status=zero、remaining=[]
    修复后（2026-12-02）：两侧 holds=False，fail_why 形如
    「两组都在第 N 周达峰，没有谁更早（要求严格早于另一组）」。

    本用例保留作回归保护：数据里每一张「两组同周达峰」的图都必须判 False。
    """

    def test_peak_order_equal_peak_week_should_not_hold(self):
        def peak_week(values):
            best = max(values)
            weeks = [i + 1 for i, v in enumerate(values) if v == best]
            return weeks[0] if len(weeks) == 1 else None

        checked = 0
        for set_obj in engine.load_data()["sets"]:
            for chart in set_obj["charts"]:
                peak_a = peak_week(chart["series"]["A"])
                peak_b = peak_week(chart["series"]["B"])
                if peak_a is None or peak_b is None or peak_a != peak_b:
                    continue
                checked += 1
                for earlier in ("A", "B"):
                    fact = engine.make_fact("peak_order", {"earlier": earlier})
                    evaluation = engine.evaluate_fact(fact, chart["series"])
                    with self.subTest(set=set_obj["id"], chart=chart["key"], earlier=earlier):
                        self.assertFalse(
                            evaluation["holds"],
                            f"{set_obj['id']}/{chart['key']}：A、B 都在第 {peak_a} 周达峰，"
                            f"peak_order earlier={earlier} 应判 False（严格早），"
                            f"实际 holds=True，why={evaluation['evidence'][0]['why']!r}",
                        )
                        self.assertTrue(evaluation["fail_why"], "同周达峰要给出可读原因")
                        self.assertRegex(evaluation["fail_why"], r"周达峰")
                        evidence = evaluation["evidence"][0]
                        self.assertEqual(evidence["weeks"], [peak_a, peak_b])
                        self.assertTrue(evidence["readings"].strip())
        self.assertGreater(checked, 0, "当前题库应至少有一张两组同周达峰的图供该回归用例覆盖")


if __name__ == "__main__":
    unittest.main(verbosity=2)
