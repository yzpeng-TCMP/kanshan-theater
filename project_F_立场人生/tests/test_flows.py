"""页面流程测试：用 Flask 测试客户端从入口走到复盘，覆盖四条路径的关键状态。"""

from __future__ import annotations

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
    assert "知乎答主观点（待补齐）" in text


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
