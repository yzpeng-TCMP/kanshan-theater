"""页面流程测试：用 Flask 测试客户端从入口走到复盘，覆盖四条路径的关键状态。"""

from __future__ import annotations

from random import Random

import pytest

from app import create_app


@pytest.fixture()
def client():
    app = create_app()
    app.config.update(TESTING=True)
    with app.test_client() as test_client:
        yield test_client


def page_text(response):
    return response.get_data(as_text=True)


def vote(client, rule_id="reassign", note="先保证活动有人负责"):
    return client.post("/vote", data={"rule_id": rule_id, "vote_note": note}, follow_redirects=True)


def act(client, action_id="handoff_exit"):
    return client.post("/act", data={"action_id": action_id}, follow_redirects=True)


def to_reflect(client):
    return client.post("/next", follow_redirects=True)


def reflect(client, text="都换领队了，投诉肯定查实了"):
    return client.post("/reflect", data={"reflect_text": text}, follow_redirects=True)


def reach_review(client, rule_id="reassign", action_id="handoff_exit", text="都换领队了，投诉肯定查实了"):
    vote(client, rule_id)
    act(client, action_id)
    to_reflect(client)
    return reflect(client, text)


def test_vote_page_renders(client):
    response = client.get("/")
    assert response.status_code == 200
    text = page_text(response)
    assert "投诉还没核实" in text
    assert "临时更换本场领队" in text
    assert "保留本场领队，相关联络改走独立渠道" in text
    assert "群成员猜测" in text
    assert "待核实" in text
    assert "演练设定" in text


def test_full_path_reassign_exit(client):
    text = page_text(vote(client))
    assert "你现在是：原领队" in text
    assert "本场安排：临时更换本场领队" in text

    text = page_text(act(client))
    assert "公开公告" in text
    assert "群成员猜测" in text
    assert "副领队" in text
    assert "布置志愿者" in text
    assert "待确认" in text
    assert "待核实" in text

    text = page_text(to_reflect(client))
    assert "先别回看" in text
    assert "这个人为什么为难" in text

    text = page_text(reflect(client))
    assert "预写核对提示" in text
    assert "退出影响了本场的哪一项分工" in text
    assert "你刚才写的原话" in text
    assert "都换领队了，投诉肯定查实了" in text
    assert "材料与出处" in text
    assert "知乎答主观点" in text


def test_retain_path_followup_and_pending(client):
    text = page_text(reach_review(client, "retain", "request_regroup", "联络员收到了，我明天可以直接去新组"))
    assert "联络员收到的是什么" in text
    assert "本局记录" in text
    assert "待确认" in text
    assert "待核实" in text


def test_supplement_and_revise(client):
    reach_review(client)
    text = page_text(
        client.post(
            "/supplement",
            data={"supplement_text": "公告确认本场换了领队，投诉仍待核实。"},
            follow_redirects=True,
        )
    )
    assert "已保存的补写" in text
    assert "公告确认本场换了领队，投诉仍待核实。" in text

    text = page_text(client.post("/revise", data={"choice": "keep"}, follow_redirects=True))
    assert "已另存的新判断" in text
    assert "维持原票" in text

    text = page_text(
        client.post(
            "/revise",
            data={"choice": "condition", "condition_text": "如果核查超过三天，就改由副领队长期接手。"},
            follow_redirects=True,
        )
    )
    assert "加一个条件后维持" in text
    assert "如果核查超过三天" in text


def test_switch_vote_saved(client):
    reach_review(client)
    text = page_text(client.post("/revise", data={"choice": "switch"}, follow_redirects=True))
    assert "已另存的新判断" in text
    assert "改投另一条规则" in text
    assert "如果重玩" in text


def mixed_text(rng, byte_count):
    pairs = (
        chr(rng.randint(0x4E00, 0x9FFF)) + chr(rng.randint(0x1F300, 0x1F5FF))
        for _ in range(byte_count // 7)
    )
    return "".join(pairs) + "a" * (byte_count % 7)


def test_full_unicode_round_survives_refresh(client):
    rng = Random(20261203)
    vote_note, act_note, original, supplement, condition, variant = (
        mixed_text(rng, size) for size in (180, 180, 720, 540, 300, 240)
    )
    forms = (
        ("/vote", {"rule_id": "reassign", "vote_note": vote_note}),
        ("/act", {"action_id": "handoff_stay", "act_note": act_note}),
        ("/next", {}),
        ("/reflect", {"reflect_text": original}),
        ("/supplement", {"supplement_text": supplement}),
        ("/revise", {"choice": "condition", "condition_text": condition}),
        ("/variant", {"on": "1", "variant_note": variant}),
    )
    for path, data in forms:
        response = client.post(path, data=data)
        assert response.status_code == 303, path
        assert len(response.headers["Set-Cookie"].encode("latin-1")) <= 3800

    review = page_text(client.get("/"))
    for saved_text in (vote_note, act_note, original, supplement, condition, variant):
        assert saved_text in review
    other_client = client.application.test_client()
    assert "你的第一票" in page_text(other_client.get("/"))


def test_over_limit_supplement_preserves_review(client):
    reach_review(client, text="已经保存的原话🌱")
    client.post("/supplement", data={"supplement_text": "已经保存的补写🧭"})
    client.post("/revise", data={"choice": "condition", "condition_text": "本场安排仍待核实📝"})

    response = client.post("/supplement", data={"supplement_text": "要" * 179 + "🌱"})

    assert response.status_code == 422
    assert "超过 540 字节" in page_text(response)
    assert "Set-Cookie" not in response.headers
    review = page_text(client.get("/"))
    assert "已经保存的原话🌱" in review
    assert "已经保存的补写🧭" in review
    assert "本场安排仍待核实📝" in review


def test_cookie_budget_preserves_legacy_review(client):
    reach_review(client)
    client.post("/revise", data={"choice": "condition", "condition_text": "只适用本场"})
    rng = Random(20261203)
    with client.session_transaction() as active_session:
        game = active_session["game"]
        active_session["game"] = dict(
            game,
            vote_note=mixed_text(rng, 560),
            act_note=mixed_text(rng, 560),
            reflect_text=mixed_text(rng, 1550),
            revise=dict(game["revise"], condition_text=mixed_text(rng, 560)),
        )
    before = page_text(client.get("/"))

    response = client.post("/supplement", data={"supplement_text": mixed_text(rng, 540)})

    assert response.status_code == 422
    assert "本局已接近文字容量上限" in page_text(response)
    assert "Set-Cookie" not in response.headers
    assert page_text(client.get("/")) == before


def test_stale_vote_preserves_review_and_replay_starts_fresh(client):
    reach_review(client)
    client.post("/supplement", data={"supplement_text": "原话之后的补写"})
    client.post("/revise", data={"choice": "condition", "condition_text": "只适用本场"})
    client.post("/variant", data={"on": "1", "variant_note": "仍需完成核查"})
    before = page_text(client.get("/"))

    rejected = vote(client, "retain")

    assert rejected.status_code == 422
    assert "首票已保存" in page_text(rejected)
    assert "Set-Cookie" not in rejected.headers
    assert page_text(client.get("/")) == before
    client.post("/replay")
    assert "你现在是：提出投诉的成员" in page_text(vote(client, "retain"))


@pytest.mark.parametrize(
    "route, data, section",
    [
        ("/supplement", {"supplement_text": "投诉仍待核实。"}, "review-supplement"),
        ("/revise", {"choice": "keep"}, "review-judgment"),
        ("/variant", {"on": "1"}, "review-variant"),
    ],
)
def test_review_actions_return_to_their_section(client, route, data, section):
    reach_review(client)
    response = client.post(route, data=data, follow_redirects=True)

    assert response.history[-1].status_code == 303
    assert response.history[-1].location == f"/#{section}"
    assert f'id="{section}"' in page_text(response)


def test_variant_toggle_and_note(client):
    reach_review(client)
    text = page_text(client.post("/variant", data={"on": "1"}, follow_redirects=True))
    assert "相关情况仍在独立核实" in text
    assert "群成员现在能确定什么" in text

    text = page_text(
        client.post(
            "/variant",
            data={"on": "1", "variant_note": "公告只确认本场安排，核查仍待完成。"},
            follow_redirects=True,
        )
    )
    assert "公告只确认本场安排，核查仍待完成。" in text

    text = page_text(client.post("/variant", data={"on": "0"}, follow_redirects=True))
    assert "展开变式" in text


def test_replay_clears_previous_round(client):
    reach_review(client)
    text = page_text(client.post("/replay", follow_redirects=True))
    assert "你的第一票" in text
    assert "你刚才写的原话" not in text
    assert "都换领队了，投诉肯定查实了" not in text


def test_invalid_action_is_rejected(client):
    vote(client, "reassign")
    text = page_text(client.post("/act", data={"action_id": "request_regroup"}, follow_redirects=True))
    assert "不属于规则" in text
    assert "你现在是：原领队" in text


def test_act_before_vote_is_rejected(client):
    text = page_text(client.post("/act", data={"action_id": "handoff_stay"}, follow_redirects=True))
    assert "还没有完成首票" in text
    assert "你的第一票" in text


def test_empty_reflection_is_rejected(client):
    vote(client)
    act(client)
    to_reflect(client)
    text = page_text(client.post("/reflect", data={"reflect_text": "   "}, follow_redirects=True))
    assert "先写一句你的解释" in text
    assert "先别回看" in text


def test_review_shows_verified_references(client):
    reach_review(client)
    text = page_text(client.get("/"))
    assert "https://www.zhihu.com/court/terms" in text
    assert "Royal Holloway" in text
    assert "香港中文大学" in text


def test_verified_zhihu_sources_show_original_links(client):
    sources = client.application.config["CASE"]["sources"]
    question = sources["question"]
    homepage = page_text(client.get("/"))
    assert "知乎原问题" in homepage
    assert f'href="{question["url"]}"' in homepage
    assert question["title"] in homepage

    review = page_text(reach_review(client))
    for answer in sources["answers"]:
        assert f'href="{answer["url"]}"' in review
        assert f'{answer["author"]}的知乎原回答' in review
        assert answer["summary"] in review
        assert answer["supports"] in review
    assert review.count("已核对</span>") == 2


def test_pending_zhihu_sources_show_status_without_link(client):
    sources = client.application.config["CASE"]["sources"]
    question = sources["question"]
    pending_answer, verified_answer = sources["answers"]
    pending_reference = sources["references"][0]
    question["status"] = pending_answer["status"] = pending_reference["status"] = "pending"

    homepage = page_text(client.get("/"))
    assert "待核对" in homepage
    assert question["url"] not in homepage

    review = page_text(reach_review(client))
    assert pending_answer["topic"] in review
    assert pending_answer["url"] not in review
    assert pending_answer["summary"] not in review
    assert pending_reference["url"] not in review
    assert review.count("待核对") == 2
    assert f'href="{verified_answer["url"]}"' in review


@pytest.mark.parametrize(
    "rule_id, action_id, expected_followup",
    [
        ("reassign", "handoff_stay", "公告确认了哪一项安排"),
        ("reassign", "handoff_exit", "退出影响了本场的哪一项分工"),
        ("retain", "request_regroup", "联络员收到的是什么"),
        ("retain", "withdraw_signup", "名额已释放"),
    ],
)
def test_four_paths_reach_review(client, rule_id, action_id, expected_followup):
    text = page_text(
        reach_review(client, rule_id, action_id, "我的第一反应是这样，先看看记录。")
    )
    assert "预写核对提示" in text
    assert expected_followup in text
    assert "待核实" in text


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json()["ok"] is True
