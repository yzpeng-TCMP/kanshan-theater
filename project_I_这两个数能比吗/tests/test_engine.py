# -*- coding: utf-8 -*-
"""引擎验收测试。

覆盖：
1. 6 条留出问法的期望路径（答案 / 一次澄清 / 资料不足）；
2. 澄清后的重算（换主语不沿用上一次数字）；
3. 比较与差额归因；
4. 校园合成材料的迁移三题；
5. 草稿核对的示例与干净版本；
6. 反编造不变量：回答里的数字必须能回到 corpus。
"""

from datetime import date

import corpus
import engine

DATA_YEAR = corpus.DATA_YEAR


def fact_ids(turn):
    return [item.get("fact_id") for item in turn.get("evidence", []) if item.get("fact_id")]


def all_text(turn):
    import json

    return json.dumps(turn, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 1. 六条留出问法
# ---------------------------------------------------------------------------

HELD_OUT = [
    ("2024 年深圳全市轨道交通客运量是多少？", "answer", "A_RAIL_RIDERSHIP_2024"),
    ("深铁运营负责的线路 2024 年全年客运量", "answer", "B_OPERATOR_RIDERSHIP_2024"),
    ("深圳地铁 2024 年客流", "clarify", None),
    ("2024 年深圳地铁有多少人坐过？", "clarify", None),
    ("2025 年深圳地铁客运量是多少？", "insufficient", None),
    ("能证明另一家全年承担了两数之差吗？", "insufficient", None),
]


def test_held_out_paths():
    for query, expected_turn, expected_fact in HELD_OUT:
        turn = engine.analyze(query)
        assert turn["turn"] == expected_turn, "%s -> %s" % (query, turn["turn"])
        if expected_fact:
            assert expected_fact in fact_ids(turn), query


def test_city_answer_has_subject_unit_source():
    turn = engine.analyze("2024 年深圳全市轨道交通客运量是多少？")
    answer = turn["answer"]
    assert answer["headline"] == "30.97"
    assert answer["unit"] == "亿人次"
    assert "深圳全市轨道交通" in answer["sentence"]
    assert "亿人次" in answer["sentence"]
    assert fact_ids(turn) == ["A_RAIL_RIDERSHIP_2024", "A_GROWTH_2024"]
    assert turn["evidence"][0]["source_id"] == "A"


def test_operator_answer_names_excluded_scope():
    turn = engine.analyze("2024 年深铁运营负责的线路客运量")
    sentence = turn["answer"]["sentence"]
    assert "28.54" in sentence
    assert "不含港铁运营线路和有轨电车" in sentence
    assert turn["evidence"][0]["source_id"] == "B"


def test_scope_clarify_then_switch_subject():
    first = engine.analyze("深圳地铁 2024 年客流")
    assert first["turn"] == "clarify"
    assert {option["value"] for option in first["clarify"]["options"]} == {"city", "operator"}

    city = engine.analyze("深圳地铁 2024 年客流", assumption="city")
    operator = engine.analyze("深圳地铁 2024 年客流", assumption="operator")
    assert city["answer"]["headline"] == "30.97"
    assert operator["answer"]["headline"] == "28.54"
    assert "深圳全市轨道交通" in city["answer"]["sentence"]
    assert "不含港铁" in operator["answer"]["sentence"]
    # 换主语后不能沿用上一次的数字
    assert "30.97" not in operator["answer"]["sentence"]


def test_people_clarify_and_dedup_gap():
    first = engine.analyze("2024 年深圳地铁有多少人坐过？")
    assert first["turn"] == "clarify"
    assert {option["value"] for option in first["clarify"]["options"]} == {"dedup", "trips"}

    dedup = engine.analyze("2024 年深圳地铁有多少人坐过？", assumption="dedup")
    assert dedup["turn"] == "insufficient"
    assert "按人去重" in dedup["insufficient"]["title"]
    assert dedup["insufficient"]["missing"]
    assert "同一个人坐两趟" in dedup["insufficient"]["reason"]

    trips = engine.analyze("2024 年深圳地铁有多少人坐过？", assumption="trips")
    assert trips["turn"] == "clarify"  # 仍是"人次"问法，范围待确认
    assert {option["value"] for option in trips["clarify"]["options"]} == {"city", "operator"}

    # 澄清链：选择「总客运量」后再选范围，应直接得到答案，不能回环到人数澄清
    chain_city = engine.analyze("2024 年深圳地铁有多少人坐过？", assumptions=["trips", "city"])
    assert chain_city["turn"] == "answer"
    assert chain_city["answer"]["headline"] == "30.97"
    chain_operator = engine.analyze("2024 年深圳地铁有多少人坐过？", assumptions=["trips", "operator"])
    assert chain_operator["turn"] == "answer"
    assert chain_operator["answer"]["headline"] == "28.54"


def test_metric_clarify_chain_can_reach_answer():
    turn = engine.analyze("你好", assumptions=["ridership", "city"])
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "30.97"


def test_dedup_explicit_query_goes_insufficient():
    turn = engine.analyze("2024 年深圳全市轨道交通有多少名不同乘客")
    assert turn["turn"] == "insufficient"
    assert "按人去重" in turn["insufficient"]["title"]


def test_year_preserved_and_not_replaced():
    turn = engine.analyze("2025 年深圳地铁客运量是多少？")
    assert turn["turn"] == "insufficient"
    assert turn["parsed"]["year"] == 2025
    assert "2025" in turn["insufficient"]["title"] + " ".join(
        item.get("field", "") for item in turn["insufficient"]["missing"]
    )
    assert "30.97" not in all_text(turn["insufficient"])
    assert any("保留" in item for item in turn["insufficient"]["kept"])


def test_relative_year_resolution():
    last_year = date.today().year - 1
    turn = engine.analyze("去年深圳地铁有多少人坐过？")
    assert turn["parsed"]["year"] == last_year
    if last_year != DATA_YEAR:
        assert turn["turn"] == "insufficient"


def test_compare_fields():
    turn = engine.analyze("这两个数能比吗？")
    assert turn["turn"] == "compare"
    compare = turn["compare"]
    assert len(compare["rows"]) == 4
    statuses = {row["field"]: row["status"] for row in compare["rows"]}
    assert statuses["年份"] == "same"
    assert statuses["统计范围"] == "diff"
    assert statuses["指标"] == "same"
    assert statuses["单位"] == "same"
    assert compare["difference"]["value"] == "2.43"
    assert "计算值" in compare["difference"]["note"]
    assert {item["source_id"] for item in turn["evidence"]} == {"A", "B"}


def test_difference_attribution_not_proven():
    turn = engine.analyze("能证明另一家全年承担了两数之差吗？")
    assert turn["turn"] == "insufficient"
    missing = " ".join(item["field"] for item in turn["insufficient"]["missing"])
    assert "港铁" in missing
    assert "分运营方" in missing
    # 不能把差额写成另一家的数
    reason = turn["insufficient"]["reason"]
    assert "不能" in reason
    assert "另一家" in reason


# ---------------------------------------------------------------------------
# 2. 其它可回答路径
# ---------------------------------------------------------------------------


def test_public_transit_total():
    turn = engine.analyze("2024 年深圳公共交通客运总量")
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "41.66"
    assert "公共交通客运总量" in turn["answer"]["sentence"]


def test_growth_city():
    turn = engine.analyze("2024 年深圳全市轨道交通客运量同比增长多少")
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "14.2"
    assert turn["answer"]["unit"] == "%"


def test_growth_operator_missing():
    turn = engine.analyze("2024 年深铁运营客运量同比增长多少")
    assert turn["turn"] == "insufficient"
    assert "同比" in all_text(turn["insufficient"])


def test_daily_city_is_derived():
    turn = engine.analyze("2024 年深圳全市轨道交通日均客流")
    assert turn["turn"] == "answer"
    assert turn["answer"]["kind"] == "derived"
    assert turn["answer"]["headline"] == "846.2"
    assert "计算值" in turn["answer"]["sentence"]
    assert turn["answer"]["formula"]


def test_daily_operator_is_original():
    turn = engine.analyze("2024 年深铁运营日均客流")
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "779.68"
    assert "不含港铁运营线路和有轨电车" in turn["evidence"][0]["quote"]


def test_other_operator_insufficient():
    turn = engine.analyze("2024 年港铁深圳全年客运量")
    assert turn["turn"] == "insufficient"
    assert "其他运营方" in all_text(turn["insufficient"])


def test_guide_turn_for_short_input():
    turn = engine.analyze("你好")
    assert turn["turn"] in ("guide", "clarify")


# ---------------------------------------------------------------------------
# 3. 反编造不变量
# ---------------------------------------------------------------------------


def test_answer_headline_always_comes_from_corpus():
    queries = [
        "2024 年深圳全市轨道交通客运量是多少？",
        "2024 年深铁运营负责的线路客运量",
        "2024 年深圳公共交通客运总量",
        "2024 年深圳全市轨道交通客运量同比增长多少",
        "2024 年深圳全市轨道交通日均客流",
        "2024 年深铁运营日均客流",
    ]
    known = {fact["display"] for fact in corpus.FACTS.values()} | {
        item["display"] for item in corpus.DERIVED.values()
    }
    for query in queries:
        turn = engine.analyze(query)
        assert turn["turn"] == "answer"
        combined = (turn["answer"]["headline"] + turn["answer"]["unit"]).replace(" ", "")
        assert any(combined in display.replace(" ", "") for display in known), (query, combined)


def test_evidence_quotes_exist_in_sources():
    turn = engine.analyze("2024 年深铁运营负责的线路客运量")
    for item in turn["evidence"]:
        source = corpus.SOURCES[item["source_id"]]
        assert item["quote_id"] in source["quotes"], item["quote_id"]
        assert source["quotes"][item["quote_id"]]["text"] == item["quote"]


def test_analysis_is_deterministic():
    query = "2024 年深圳全市轨道交通客运量是多少？"
    first = engine.analyze(query)
    second = engine.analyze(query)
    assert first == second


# ---------------------------------------------------------------------------
# 4. 校园迁移材料
# ---------------------------------------------------------------------------


def test_campus_growth():
    turn = engine.analyze("全馆 11 月比 10 月增长多少？")
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "25"
    assert "1,250" in turn["answer"]["sentence"]
    assert "1,000" in turn["answer"]["sentence"]


def test_campus_cross_scope_rejected():
    turn = engine.analyze("把 800 接在 1000 后面，能说全馆借阅下降吗？")
    assert turn["turn"] == "answer"
    assert "退回" in turn["answer"]["sentence"]
    assert "自助服务台" in turn["answer"]["sentence"]


def test_campus_dedup_missing():
    turn = engine.analyze("11 月有多少名不同的借书人？")
    assert turn["turn"] == "insufficient"
    assert "人数" in turn["insufficient"]["title"]


def test_transfer_check_all_correct():
    result = engine.transfer_check(
        {"q1_increment": "250", "q1_growth": "25", "q2": "B", "q3": "C"}
    )
    assert result["score"] == "3/3"
    assert all(item["correct"] for item in result["results"])


def test_transfer_check_common_mistake():
    result = engine.transfer_check(
        {"q1_increment": "250", "q1_growth": "20", "q2": "A", "q3": "A"}
    )
    assert result["score"] == "0/3"
    q1 = result["results"][0]
    assert "1,250" in q1["detail"]
    assert "1,000" in q1["detail"]


def test_transfer_check_empty():
    result = engine.transfer_check({})
    assert result["score"] == "0/3"


# ---------------------------------------------------------------------------
# 5. 草稿核对
# ---------------------------------------------------------------------------


def test_sample_draft_flags_five_issues():
    result = engine.check_draft(corpus.SAMPLE_DRAFT)
    draft = result["draft"]
    assert draft["error_count"] == 2
    assert draft["warning_count"] == 3
    titles = [item["title"] for item in draft["annotations"]]
    assert any("主语" in title for title in titles)
    assert any("另一家" in title for title in titles)
    assert any("每个深圳人" in title for title in titles)
    assert any("出行总量" in title for title in titles)
    assert any("多少人坐过" in title for title in titles)
    assert draft["corrected"]
    assert "30.97" in draft["corrected"] and "28.54" in draft["corrected"]


def test_clean_draft_has_no_errors():
    result = engine.check_draft(corpus.SAMPLE_DRAFT_CLEAN)
    draft = result["draft"]
    assert draft["error_count"] == 0
    assert draft["warning_count"] == 0
    assert len(draft["supported"]) >= 3


def test_draft_unit_error_detected():
    result = engine.check_draft("2024 年深圳地铁客运量 30.97 万人次。")
    titles = [item["title"] for item in result["draft"]["annotations"]]
    assert any("单位" in title for title in titles)


def test_draft_unknown_number_flagged():
    result = engine.check_draft("2024 年深圳地铁客运量约 99.9 亿人次。")
    assert result["draft"]["unknown_numbers"]
    assert any("无法" in item["title"] for item in result["draft"]["annotations"])


# ---------------------------------------------------------------------------
# 6. 模型字段合并：模型只提字段，不改证据
# ---------------------------------------------------------------------------


def test_model_fields_fill_unknown_scope():
    turn = engine.analyze(
        "深圳地铁那个数",
        model_fields={"scope": "city", "metric": "ridership", "year": None, "confidence": 0.9},
    )
    assert turn["mode"] == "model"
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "30.97"
    assert turn["evidence"][0]["source_id"] == "A"


def test_model_invalid_fields_ignored():
    turn = engine.analyze("你好", model_fields={"scope": "invalid", "metric": "invented"})
    assert turn["turn"] in ("guide", "clarify")


def test_model_cannot_change_answer_value():
    turn = engine.analyze(
        "2024 年深圳全市轨道交通客运量是多少？",
        model_fields={"scope": "operator", "metric": "ridership"},
    )
    # 规则已能确定范围，模型不覆盖；证据仍来自原文
    assert turn["answer"]["headline"] == "30.97"


# ---------------------------------------------------------------------------
# 7. 独立复核问题回归（M1–M5、L1）
# ---------------------------------------------------------------------------


def test_short_correct_draft_has_no_false_positive():
    text = "2024 年深圳全市轨道交通客运量 30.97 亿人次；深铁运营负责的线路 28.54 亿人次。"
    draft = engine.check_draft(text)["draft"]
    assert draft["error_count"] == 0
    assert draft["warning_count"] == 0
    assert len(draft["supported"]) == 2


def test_draft_year_check_is_general():
    clean = engine.check_draft("2024 年深圳全市轨道交通客运量为 30.97 亿人次。")["draft"]
    assert clean["error_count"] == 0
    for year in (2019, 2023, 2025, 2026, 2027):
        draft = engine.check_draft("%d 年深圳全市轨道交通客运量为 30.97 亿人次。" % year)["draft"]
        assert draft["error_count"] == 1, year
        titles = [item["title"] for item in draft["annotations"]]
        assert "年份与材料不符" in titles, year
        assert not any(item["claim"] == "30.97 亿人次" for item in draft["supported"]), year


def test_draft_comparative_year_not_flagged():
    """合法同比表述里的材料外年份是基准年，不应报「年份与材料不符」。"""
    for marker in ("比", "较", "与"):
        text = "2024 年深圳全市轨道交通客运量为 30.97 亿人次，%s 2023 年增长 14.2%%。" % marker
        draft = engine.check_draft(text)["draft"]
        assert draft["error_count"] == 0, (marker, draft["annotations"])
    # 直接写成 2023 年数据仍然必须报错
    draft = engine.check_draft("2023 年深圳全市轨道交通客运量为 30.97 亿人次。")["draft"]
    assert draft["error_count"] == 1


def test_daily_with_renci_still_daily():
    turn = engine.analyze("2024 年深圳全市轨道交通日均客运量是多少人次？")
    assert turn["turn"] == "answer"
    assert turn["answer"]["headline"] == "846.2"
    assert turn["answer"]["kind"] == "derived"


def test_multi_year_query_is_insufficient():
    turn = engine.analyze("2024 年深圳全市轨道交通客运量比 2025 年多多少？")
    assert turn["turn"] == "insufficient"
    assert turn["parsed"]["years"] == [2024, 2025]
    text = all_text(turn["insufficient"])
    assert "30.97" not in text and "28.54" not in text
    assert "2025" in text


def test_premise_correction_for_wrong_scope():
    turn = engine.analyze("2024 年深铁运营全年客运量是 30.97 亿人次吧？")
    assert turn["answer"]["headline"] == "28.54"
    caveats = " ".join(turn["answer"]["caveats"])
    assert "30.97" in caveats and "全市" in caveats

    turn = engine.analyze("2024 年深圳全市轨道交通客运量 28.54 亿人次，对吗？")
    assert turn["answer"]["headline"] == "30.97"
    caveats = " ".join(turn["answer"]["caveats"])
    assert "28.54" in caveats and "深铁运营" in caveats


def test_premise_correction_for_wrong_unit():
    turn = engine.analyze("2024 年深圳全市轨道交通客运量是 30.97 万人次吗？")
    caveats = " ".join(turn["answer"]["caveats"])
    assert "亿人次" in caveats and "万人次" in caveats


def test_premise_correction_for_difference_attribution():
    turn = engine.analyze("2.43 亿人次是不是港铁深圳 2024 年的客运量？")
    assert turn["turn"] == "insufficient"
    can_say = " ".join(turn["insufficient"]["can_say"])
    assert "2.43" in can_say and "不能" in can_say


# ---------------------------------------------------------------------------
# 8. 语料完整性审计：事实必须能回到原文
# ---------------------------------------------------------------------------


def test_every_fact_quote_exists():
    for fact_id, fact in corpus.FACTS.items():
        source = corpus.SOURCES[fact["source"]]
        assert fact["quote"] in source["quotes"], fact_id


def test_every_fact_value_appears_in_quote():
    for fact_id, fact in corpus.FACTS.items():
        quote = corpus.SOURCES[fact["source"]]["quotes"][fact["quote"]]["text"]
        assert str(fact["value"]) in quote, (fact_id, fact["value"])


def test_derived_values_match_formula():
    assert corpus.DERIVED["D_DAILY_CITY_2024"]["value"] == round(30.97e8 / 366 / 1e4, 1)
    assert corpus.DERIVED["D_DIFF_AB"]["value"] == round(30.97 - 28.54, 2)
    assert corpus.DERIVED["D_PER_CAPITA"]["value"] == round(30.97e8 / 1.79895e7, 1)


def test_operator_quote_excludes_hkmtr_and_tram():
    quote = corpus.SOURCES["B"]["quotes"]["B-OPERATOR"]["text"]
    assert "不含港铁运营线路和有轨电车" in quote
    assert "28.54" in quote


def test_sources_carry_status_note():
    for source in corpus.SOURCES.values():
        assert source["status"] in ("link_ok", "link_broken", "synthetic")
        assert source["status_note"]


def test_no_unsupported_year_number_mix():
    turn = engine.analyze("2025 年深圳全市轨道交通客运量")
    assert turn["turn"] == "insufficient"
    text = all_text(turn)
    assert "30.97" not in text and "28.54" not in text
