"""《立场人生》第 3 轮全链路集成测试（真实 SQLitePlayerBackend + 后台消费线程 + 离线替身）。"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from app import create_app
from generation.contracts import ERROR_TIMEOUT, ProviderCallError
from player_web.preview_samples import build_preview_ready_payload
from sources.zhihu_cli import ZhihuCLIAdapter
from tests.generation_fixtures import FakeModelClient
from tests.test_storage_and_worker import _build_review_pass_for_game


def _extract_req_id(location: str) -> str:
    match = re.search(r"/(?:waiting|result|act1)/([^/?]+)", location)
    assert match is not None, f"unexpected location: {location}"
    return match.group(1)


def _extract_hidden_input(html: str, name: str) -> str:
    match = re.search(
        rf'name="{re.escape(name)}"\s+value="([^"]*)"',
        html,
    )
    assert match is not None, f"missing hidden input {name}"
    return match.group(1)


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=["zhihu-cli"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _make_online_ready_candidate() -> Dict[str, Any]:
    return {
        "status": "ready",
        "game": {
            "role": {
                "label": "担心调休作废的一线员工",
                "target_stance_id": "side_oppose",
                "perspective": "项目旺季加班的调休经常批不下来，年底又面临清零风险。",
                "is_composite": False,
                "composite_note": None,
                "claim_ids": ["c1"],
            },
            "claims": [
                {
                    "id": "c1",
                    "text": "员工提到项目旺季加班换来的调休经常排不出来，年底还作废。",
                    "kind": "reported",
                    "evidence_ids": ["e1"],
                    "basis": None,
                },
                {
                    "id": "c2",
                    "text": "若当场要求折算加班费，可能先面临主管审批与预算核算的拉锯。",
                    "kind": "inferred",
                    "evidence_ids": ["e1"],
                    "basis": "基于调休难以兑现与部门按调休核算的常见冲突推演。",
                },
                {
                    "id": "c3",
                    "text": "排班确认会定在周五下午四点，全组需签字确认本月工时方案。",
                    "kind": "setting",
                    "evidence_ids": [],
                    "basis": None,
                },
            ],
            "act1": {
                "id": "act1_schedule",
                "situation": [
                    "周五下午的工时确认会上，主管希望你把本月连续周末加班全部计为年底前调休。",
                    "你知道旺季的调休经常批不下来，拖到年底还有作废的风险。",
                ],
                "claim_ids": ["c1", "c3"],
                "options": [
                    {
                        "id": "opt1_ask_cash",
                        "label": "当场提出按加班费折算，并要求写清兑现期限",
                        "change": {
                            "id": "chg_cash",
                            "description": "主管暂停签字并把你的工时单单独上报人力复核，下周的排班审批暂时冻结。",
                            "claim_ids": ["c2"],
                        },
                        "act2": {
                            "id": "act2_after_cash",
                            "uses_change_id": "chg_cash",
                            "situation": "下周三人力回复预算紧张，只同意折算一半加班费或把其余工时转入下季度。",
                            "constraint": "由于你的工时单已进入正式复核流程，无法再按口头约定私下补休，只能在折中方案与书面申诉间取舍。",
                            "claim_ids": ["c1", "c2"],
                            "options": [
                                {
                                    "id": "opt2_cash_split",
                                    "label": "接受一半现金折算，另一半写明跨季顺延",
                                    "ending": {
                                        "id": "end_cash_split",
                                        "result": "你拿回了部分确定性的现金补偿，并避免其余工时在年底自动清零。",
                                        "still_unknown": ["下季度实际排期是否仍会出现人手紧张导致顺延再次受阻。"],
                                        "claim_ids": ["c1", "c2"],
                                    },
                                },
                                {
                                    "id": "opt2_cash_appeal",
                                    "label": "坚持全额折算并留存考勤记录走书面申诉",
                                    "ending": {
                                        "id": "end_cash_appeal",
                                        "result": "你守住了依法结算的底线，但短期内需要投入精力整理考勤证据并承受团队关系紧张。",
                                        "still_unknown": ["公司最终审批周期及后续绩效考核是否受影响。"],
                                        "claim_ids": ["c1", "c2"],
                                    },
                                },
                            ],
                        },
                    },
                    {
                        "id": "opt1_take_leave",
                        "label": "先签字同意调休，口头请主管下月帮忙批假",
                        "change": {
                            "id": "chg_leave",
                            "description": "本月工时单顺利通过，但系统里所有加班都被登记为年底到期的普通调休余额。",
                            "claim_ids": ["c1"],
                        },
                        "act2": {
                            "id": "act2_after_leave",
                            "uses_change_id": "chg_leave",
                            "situation": "次月新需求突然插队，你提交的三天调休申请被以交付紧张为由退回。",
                            "constraint": "因为工时已按年底到期调休入账，距离清零只剩两个月，你不再有直接要求按加班费结算的依据。",
                            "claim_ids": ["c1"],
                            "options": [
                                {
                                    "id": "opt2_leave_split",
                                    "label": "拆成每周五半天零星请假，尽量把余额用掉",
                                    "ending": {
                                        "id": "end_leave_split",
                                        "result": "你勉强消耗了部分调休余额，但没能获得完整休息，也消耗了额外沟通成本。",
                                        "still_unknown": ["年末冲刺阶段零星半天假是否仍会被临时叫停。"],
                                        "claim_ids": ["c1"],
                                    },
                                },
                                {
                                    "id": "opt2_leave_escalate",
                                    "label": "带被退回的审批记录找人力申请取消年底作废限制",
                                    "ending": {
                                        "id": "end_leave_escalate",
                                        "result": "你把“批不出假却要清零”的矛盾摆上了台面，争取特批延期但结果尚不确定。",
                                        "still_unknown": ["人力是否会为单个员工破例修改清零规则。"],
                                        "claim_ids": ["c1", "c2"],
                                    },
                                },
                            ],
                        },
                    },
                ],
            },
        },
    }


def test_e2e_vote_waiting_idempotency_isolation_and_process_restart(tmp_path: Path):
    db_file = tmp_path / "e2e.db"
    ready_payload = build_preview_ready_payload(stance_id="pay_first")
    candidate = {"status": "ready", "game": ready_payload["game"]}
    review = _build_review_pass_for_game(ready_payload["game"])
    model_client = FakeModelClient([candidate, review])

    app = create_app(
        {"TESTING": True, "DB_PATH": str(db_file), "SECRET_KEY": "e2e-fixed-secret"},
        model_client=model_client,
        start_worker=False,
    )
    worker = app.extensions["standpoint"]["worker"]

    client_a = app.test_client()
    client_b = app.test_client()

    # 1. 带题页正常渲染（真实模式无预览横幅，带 submission_token 与知乎导入表单）
    ballot_resp = client_a.get("/play")
    assert ballot_resp.status_code == 200
    ballot_html = ballot_resp.get_data(as_text=True)
    assert "测试样例预览（未实时调用模型）" not in ballot_html
    assert "首演已核材料 · 5 条出处" in ballot_html
    assert "换个问题讨论" in ballot_html
    assert "带入一个有明确分歧的知乎问题" in ballot_html
    assert "粘贴任意知乎问题" not in ballot_html
    # 空库未导入预热种子时，不应承诺“首演理由留空即可开演”
    assert "首演理由留空即可开演" not in ballot_html
    token = _extract_hidden_input(ballot_html, "submission_token")
    material_version = _extract_hidden_input(ballot_html, "material_version")

    # 2. 投首票 -> 303 到等待页（queued）
    custom_reason = "我想理解对方婚前坚持写清用途时的顾虑。"
    vote_resp = client_a.post(
        "/play/vote",
        data={
            "stance_id": "pay_first",
            "reason": custom_reason,
            "material_version": material_version,
            "submission_token": token,
        },
    )
    assert vote_resp.status_code == 303
    req_id = _extract_req_id(vote_resp.headers["Location"])

    # 双击重复提交同 submission_token -> 返回同一个 request_id，绝不重复建单
    dup_resp = client_a.post(
        "/play/vote",
        data={
            "stance_id": "pay_first",
            "reason": custom_reason,
            "material_version": material_version,
            "submission_token": token,
        },
    )
    assert dup_resp.status_code == 303
    assert _extract_req_id(dup_resp.headers["Location"]) == req_id

    # 同 submission_token 改选不同立场 -> 409 冲突提示
    conflict_resp = client_a.post(
        "/play/vote",
        data={
            "stance_id": "renegotiate",
            "reason": custom_reason,
            "material_version": material_version,
            "submission_token": token,
        },
    )
    assert conflict_resp.status_code == 409

    # 3. 等待页多次刷新与状态轮询
    wait1 = client_a.get(f"/play/waiting/{req_id}")
    assert wait1.status_code == 200
    wait_html = wait1.get_data(as_text=True)
    assert 'data-is-preview="0"' in wait_html
    assert 'data-initial-status="queued"' in wait_html
    assert custom_reason in wait_html

    status_before = client_a.get(f"/play/api/status/{req_id}").get_json()
    assert status_before["ok"] is True
    assert status_before["status"] == "queued"

    # 4. 双浏览器会话隔离：client_b 无法查看或操作 client_a 的请求
    assert client_b.get(f"/play/api/status/{req_id}").status_code == 404
    assert client_b.get(f"/play/waiting/{req_id}").status_code == 302
    assert client_b.get(f"/play/game/{req_id}/act1").status_code == 302

    # 5. 后台消费线程处理任务 -> 进入 ready
    assert worker.run_once() == req_id
    assert len(model_client.calls) == 2

    status_after = client_a.get(f"/play/api/status/{req_id}").get_json()
    assert status_after["status"] == "ready"
    assert status_after["next_url"].endswith(f"/play/result/{req_id}")

    # 6. 进入第一幕（无剧透）并选择 opt1_clarify，进度写入 SQLite
    act1_resp = client_a.get(f"/play/game/{req_id}/act1")
    assert act1_resp.status_code == 200
    act1_html = act1_resp.get_data(as_text=True)
    assert "综合角色" in act1_html
    assert "打乱了原定的结婚时间表" not in act1_html
    assert "你保住了不在模糊状态下仓促签约或借债成婚的底线" not in act1_html

    choose1 = client_a.post(
        f"/play/game/{req_id}/act1", data={"option_id": "opt1_clarify"}
    )
    assert choose1.status_code == 303

    # 7. 模拟进程重启：构造全新 app2 + 相同 DB_PATH 和 SECRET_KEY，带同一匿名 Cookie 续玩
    unused_model = FakeModelClient([])
    app2 = create_app(
        {"TESTING": True, "DB_PATH": str(db_file), "SECRET_KEY": "e2e-fixed-secret"},
        model_client=unused_model,
        start_worker=False,
    )
    client_a_restarted = app2.test_client()
    session_cookie = client_a.get_cookie("session")
    assert session_cookie is not None
    client_a_restarted.set_cookie(session_cookie.key, session_cookie.value)

    # 不传 ?opt1= 也能从 SQLite player_progress 恢复第二幕，且零模型调用、无结局剧透
    act2_resp = client_a_restarted.get(f"/play/game/{req_id}/act2")
    assert act2_resp.status_code == 200
    act2_html = act2_resp.get_data(as_text=True)
    assert "打乱了原定的结婚时间表" in act2_html
    assert "你保住了不在模糊状态下仓促签约或借债成婚的底线" not in act2_html

    # 完成第二幕进入结局与复盘页
    choose2 = client_a_restarted.post(
        f"/play/game/{req_id}/act2",
        data={"opt1": "opt1_clarify", "option_id": "opt2_clarify_hold"},
    )
    assert choose2.status_code == 303
    # 即使不带 query 参数直接访问 ending 也能恢复
    end_resp = client_a_restarted.get(f"/play/game/{req_id}/ending")
    assert end_resp.status_code == 200
    end_html = end_resp.get_data(as_text=True)
    assert "你保住了不在模糊状态下仓促签约或借债成婚的底线" in end_html
    assert custom_reason in end_html
    assert "https://www.zhihu.com/question/452591842" in end_html
    assert unused_model.calls == []


def test_e2e_stranger_zhihu_url_upstream_error_empty_gap_and_cached_ready(
    tmp_path: Path,
):
    db_file = tmp_path / "stranger.db"
    cli_calls: List[List[str]] = []

    def _stub_zhihu_runner(cmd: List[str], **kwargs: Any) -> subprocess.CompletedProcess:
        cli_calls.append(list(cmd))
        if cmd[1:3] == ["question", "answers"]:
            url = cmd[cmd.index("--question-url") + 1]
            if url.endswith("/404001"):
                return _completed(
                    stdout=json.dumps({"ok": False, "error": {"code": "TIMEOUT"}}),
                    returncode=5,
                )
            if url.endswith("/404002"):
                return _completed(
                    stdout=json.dumps(
                        {"Code": 0, "Data": {"Items": [], "Paging": {"IsEnd": True}}}
                    ),
                    returncode=0,
                )
            # 模拟知乎开放平台真实 question answers 协议：只返 Summary，不含 Title/AuthorName/ContentText
            return _completed(
                stdout=json.dumps(
                    {
                        "Code": 0,
                        "Data": {
                            "Items": [
                                {
                                    "ContentType": "answer",
                                    "ContentToken": "ans_ot_1",
                                    "Url": "https://www.zhihu.com/question/404003/answer/ans_ot_1",
                                    "Summary": "项目旺季加班的调休经常排不出来，年底还作废。",
                                }
                            ],
                            "Paging": {"IsEnd": True, "Totals": 1},
                        },
                    },
                    ensure_ascii=False,
                ),
                returncode=0,
            )

        assert cmd[1:3] == ["search", "zhihu"]
        query = cmd[cmd.index("--query") + 1]
        if "404002" in query:
            return _completed(
                stdout=json.dumps({"Code": 0, "Data": {"HasMore": False, "Items": []}}),
                returncode=0,
            )
        return _completed(
            stdout=json.dumps(
                {
                    "Code": 0,
                    "Data": {
                        "HasMore": False,
                        "Items": [
                            {
                                "Title": "公司把<em>周末加班</em>全算调休合理吗？",
                                "ContentType": "answer",
                                "ContentID": "ans_ot_1",
                                "ContentText": "<em>项目旺季</em>加班的调休经常排不出来，年底还作废。",
                                "Url": "https://www.zhihu.com/question/404003/answer/ans_ot_1?utm_psn=e2e",
                                "AuthorName": "一线开发小周",
                                "VoteUpCount": 240,
                                "CommentCount": 19,
                            }
                        ],
                    },
                },
                ensure_ascii=False,
            ),
            returncode=0,
        )

    online_cand = _make_online_ready_candidate()
    online_rev = _build_review_pass_for_game(online_cand["game"])
    model_client = FakeModelClient([online_cand, online_rev])

    app = create_app(
        {"TESTING": True, "DB_PATH": str(db_file)},
        model_client=model_client,
        zhihu_adapter=ZhihuCLIAdapter(cli_cmd=["zhihu-cli"], runner=_stub_zhihu_runner),
        start_worker=False,
    )
    worker = app.extensions["standpoint"]["worker"]
    client = app.test_client()

    # 1. 上游取材超时 -> 502，明确提示上游故障可重试，绝不误判为材料不足
    err_resp = client.post(
        "/play/load-question",
        data={"question_url": "https://www.zhihu.com/question/404001"},
    )
    assert err_resp.status_code == 502
    err_html = err_resp.get_data(as_text=True)
    assert "zhihu_timeout" in err_html
    assert "这属于知乎上游临时故障，并非该题材料不足" in err_html

    # 2. 取材成功但无可用正文 -> 正常加载题面，投票后走 insufficient_material（0 次模型调用）
    empty_load = client.post(
        "/play/load-question",
        data={
            "question_url": "https://www.zhihu.com/question/404002",
            "custom_title": "无人作答的冷门问题404002",
        },
    )
    assert empty_load.status_code == 303
    empty_ballot = client.get(empty_load.headers["Location"])
    assert empty_ballot.status_code == 200
    empty_html = empty_ballot.get_data(as_text=True)
    assert "无人作答的冷门问题404002" in empty_html
    assert "ballot-cast-hint" not in empty_html
    empty_ver = _extract_hidden_input(empty_html, "material_version")

    vote_empty = client.post(
        "/play/vote",
        data={"stance_id": "side_support", "reason": "", "material_version": empty_ver},
    )
    req_empty = _extract_req_id(vote_empty.headers["Location"])
    assert worker.run_once() == req_empty
    assert len(model_client.calls) == 0

    gap_resp = client.get(f"/play/result/{req_empty}")
    assert gap_resp.status_code == 200
    gap_html = gap_resp.get_data(as_text=True)
    assert "insufficient_material" in gap_html
    assert "https://www.zhihu.com/question/404002" in gap_html

    # 3. 取材成功且有正文 -> 首次调 CLI，二次加载同题命中 SQLite 缓存，投票生成完整可玩两幕
    ok_load1 = client.post(
        "/play/load-question",
        data={"question_url": "https://www.zhihu.com/question/404003"},
    )
    assert ok_load1.status_code == 303
    cli_count_after_first = len(cli_calls)

    ok_load2 = client.post(
        "/play/load-question",
        data={"question_url": "https://m.zhihu.com/question/404003/answer/ans_ot_1"},
    )
    assert ok_load2.status_code == 303
    assert len(cli_calls) == cli_count_after_first  # 命中 SQLite 缓存未重复扣额度

    ok_ballot = client.get(ok_load2.headers["Location"])
    ok_html = ok_ballot.get_data(as_text=True)
    assert "公司把周末加班全算调休合理吗？" in ok_html
    assert "已缓存" in ok_html
    # 陌生在线知乎问题不承诺首演即时开演
    assert "首演理由留空即可开演" not in ok_html
    ok_ver = _extract_hidden_input(ok_html, "material_version")

    vote_ok = client.post(
        "/play/vote",
        data={"stance_id": "side_support", "reason": "", "material_version": ok_ver},
    )
    req_ok = _extract_req_id(vote_ok.headers["Location"])
    assert worker.run_once() == req_ok
    assert len(model_client.calls) == 2

    act1 = client.get(f"/play/game/{req_ok}/act1")
    assert act1.status_code == 200
    assert "担心调休作废的一线员工" in act1.get_data(as_text=True)


def test_e2e_prewarm_seed_zero_wait_and_retry_error_recovery(tmp_path: Path):
    db_file = tmp_path / "seed_and_retry.db"
    seeds_dir = tmp_path / "seeds"
    seeds_dir.mkdir()
    pay_ready = build_preview_ready_payload(stance_id="pay_first")
    (seeds_dir / "pay_first.json").write_text(
        json.dumps(pay_ready, ensure_ascii=False), encoding="utf-8"
    )

    reneg_ready = build_preview_ready_payload(stance_id="renegotiate")
    reneg_cand = {"status": "ready", "game": reneg_ready["game"]}
    reneg_rev = _build_review_pass_for_game(reneg_ready["game"])

    # 第一次实时生成模拟 timeout，点重试后第二次恢复为 ready
    model_client = FakeModelClient(
        [
            ProviderCallError(
                code=ERROR_TIMEOUT, retryable=True, message="模拟超时故障"
            ),
            reneg_cand,
            reneg_rev,
        ]
    )

    app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_file),
            "PREWARM_SEEDS_DIR": str(seeds_dir),
        },
        model_client=model_client,
        start_worker=False,
    )
    worker = app.extensions["standpoint"]["worker"]
    client = app.test_client()

    # 1. 首演标准空理由首票（pay_first）直接零等待 ready，0 次模型调用
    fast_vote = client.post(
        "/play/vote",
        data={"stance_id": "pay_first", "reason": ""},
    )
    fast_req = _extract_req_id(fast_vote.headers["Location"])
    wait_fast = client.get(f"/play/waiting/{fast_req}")
    assert 'data-initial-status="ready"' in wait_fast.get_data(as_text=True)
    assert client.get(f"/play/api/status/{fast_req}").get_json()["status"] == "ready"
    assert model_client.calls == []

    # 2. 未预热的另一立场（renegotiate）正常排队 -> 首次超时 -> 展示错误页保留首票 -> 重试恢复 ready
    slow_vote = client.post(
        "/play/vote",
        data={"stance_id": "renegotiate", "reason": "想核对男方为什么会按传统先给足"},
    )
    slow_req = _extract_req_id(slow_vote.headers["Location"])
    assert worker.run_once() == slow_req

    err_page = client.get(f"/play/result/{slow_req}")
    assert err_page.status_code == 200
    err_html = err_page.get_data(as_text=True)
    assert "错误码：timeout" in err_html
    assert "想核对男方为什么会按传统先给足" in err_html
    assert "重试本次生成" in err_html

    retry_resp = client.post(f"/play/retry/{slow_req}")
    assert retry_resp.status_code == 303
    assert client.get(f"/play/api/status/{slow_req}").get_json()["status"] == "queued"

    assert worker.run_once() == slow_req
    assert client.get(f"/play/api/status/{slow_req}").get_json()["status"] == "ready"
    act1_after_retry = client.get(f"/play/game/{slow_req}/act1")
    assert act1_after_retry.status_code == 200
    assert "你的首票：凑钱要挪装修款或借债，哪怕会退还也该先重谈" in act1_after_retry.get_data(as_text=True)


def test_e2e_bundled_debut_seeds_zero_wait_both_sides(tmp_path: Path):
    """空 SQLite 库启动并加载内置 sources/seeds 后，首演两侧空理由首票均直接秒开 ready 并通过 8 条路径核验。"""
    db_file = tmp_path / "bundled_seeds.db"
    unused_model = FakeModelClient([])

    app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_file),
            "PREWARM_SEEDS_DIR": "sources/seeds",
        },
        model_client=unused_model,
        start_worker=False,
    )

    # 1. 婚前先给足 -> 男方筹款（e1）四条路径完整核验
    client_pay = app.test_client()
    debut_ballot = client_pay.get("/play").get_data(as_text=True)
    assert "首演理由留空即可开演；填写后，AI 会按你的困惑重新编排" in debut_ballot
    assert "哪怕女方家说明之后会回礼或退还，但婚前凑齐彩礼要挪用装修款或四处借钱，你更站哪一边？" in debut_ballot
    assert "首演两条路线取材自不同家庭的知乎自述" in debut_ballot
    pay_option = debut_ballot.split('value="pay_first"', 1)[1].split("</label>", 1)[0]
    talk_option = debut_ballot.split('value="renegotiate"', 1)[1].split("</label>", 1)[0]
    assert "既然说好会回礼退还，婚前就该按约定先凑齐" in pay_option
    assert "换位演男方（理由留空即开）" in pay_option
    assert "凑钱要挪装修款或借债，哪怕会退还也该先重谈" in talk_option
    assert "换位演女方（理由留空即开）" in talk_option
    vote_pay = client_pay.post(
        "/play/vote", data={"stance_id": "pay_first", "reason": ""}
    )
    assert vote_pay.status_code == 303
    pay_req = _extract_req_id(vote_pay.headers["Location"])
    assert 'data-initial-status="ready"' in client_pay.get(f"/play/waiting/{pay_req}").get_data(as_text=True)
    assert client_pay.get(f"/play/api/status/{pay_req}").get_json()["status"] == "ready"

    pay_act1 = client_pay.get(f"/play/game/{pay_req}/act1").get_data(as_text=True)
    assert "筹办婚事的男方" in pay_act1
    assert "你的首票：既然说好会回礼退还，婚前就该按约定先凑齐" in pay_act1
    assert pay_act1.index("你的首票：") < pay_act1.index("筹办婚事的男方")
    assert pay_act1.count("<h2>你的处境</h2>") == 1
    pay_situation = pay_act1.split('<ul class="situation-points">', 1)[1].split("</ul>", 1)[0]
    assert pay_situation.count("<li>") == 3
    for detail in ("18.8万元", "10万元", "8.8万元", "和伴侣说过", "还不知道会回多少", "女方家当成临时变卦"):
        assert detail in pay_situation
    for forbidden in ("household-male-1", "chg_1", "chg_2", "装修得以如期进行", "16万元", "会被对方当成"):
        assert forbidden not in pay_act1

    # 路径 1 & 2：先不动装修款 -> 装修款仍在，缺的是彩礼差额，绝不出现借钱补装修或既已借到又未知的冲突
    pay_act2_1 = client_pay.get(
        f"/play/game/{pay_req}/act2?opt1=a1_opt1"
    ).get_data(as_text=True)
    pay_act2_copy = pay_act2_1.split('<div class="act2-situation">', 1)[1].split("</div>", 1)[0]
    assert "你保住了8.8万元装修款，彩礼还差8.8万元" in pay_act2_copy
    assert "装修队来催款" in pay_act2_copy
    assert "8.8万元" not in pay_act2_copy.split("</p>", 1)[1]
    assert "临时借款补装修" not in pay_act2_1
    assert "补上装修款" not in pay_act2_1
    assert "装修得以如期进行" not in pay_act2_1

    pay_end_1 = client_pay.get(
        f"/play/game/{pay_req}/ending?opt1=a1_opt1&opt2=a2_1_opt1"
    ).get_data(as_text=True)
    assert "订婚准备" in pay_end_1
    assert "最后谈成的彩礼和回礼金额" in pay_end_1
    assert '<p class="perspective-takeaway-body">你还不知道' in pay_end_1
    assert "看到了对方的顾虑" not in pay_end_1
    assert "你扮演「筹办婚事的男方」时的顾虑" in pay_end_1
    assert "https://www.zhihu.com/question/2018156788000798206/answer/2083212829167973263" in pay_end_1

    pay_end_2 = client_pay.get(
        f"/play/game/{pay_req}/ending?opt1=a1_opt1&opt2=a2_1_opt2"
    ).get_data(as_text=True)
    assert "保留装修款，尝试另筹8.8万元彩礼差额" in pay_end_2
    assert "能否借到8.8万元彩礼差额，以及借款成本" in pay_end_2
    assert "女方家最终回礼的金额和时间" in pay_end_2
    assert "装修款缺口由短期借款顶住" not in pay_end_2
    assert "男方，酒心糖三角" in pay_end_2

    # 路径 3 & 4：动用装修款 -> 彩礼备齐但装修款出现 8.8 万元缺口，终幕才揭晓 16 万回礼与装修如期
    pay_act2_2 = client_pay.get(
        f"/play/game/{pay_req}/act2?opt1=a1_opt2"
    ).get_data(as_text=True)
    assert "装修款也因此有了8.8万元的缺口" in pay_act2_2
    for spoiler in ("装修得以如期进行", "16万元"):
        assert spoiler not in pay_act2_2

    for opt2_id in ("a2_2_opt1", "a2_2_opt2"):
        end_html = client_pay.get(
            f"/play/game/{pay_req}/ending?opt1=a1_opt2&opt2={opt2_id}"
        ).get_data(as_text=True)
        assert "原回答里，女方母亲在订婚当天留下2.8万元，把16万元退给男方父母" in end_html
        assert "https://www.zhihu.com/question/2018156788000798206/answer/2083212829167973263" in end_html

    # 2. 先重新谈金额和安排 -> 同主题另一户家庭女方（e2）四条路径完整核验
    client_talk = app.test_client()
    vote_talk = client_talk.post(
        "/play/vote", data={"stance_id": "renegotiate", "reason": ""}
    )
    assert vote_talk.status_code == 303
    talk_req = _extract_req_id(vote_talk.headers["Location"])
    assert 'data-initial-status="ready"' in client_talk.get(f"/play/waiting/{talk_req}").get_data(as_text=True)
    assert client_talk.get(f"/play/api/status/{talk_req}").get_json()["status"] == "ready"

    talk_act1 = client_talk.get(f"/play/game/{talk_req}/act1").get_data(as_text=True)
    assert '<h1 class="role-cast-name">第二次与男方家沟通彩礼安排的女方</h1>' in talk_act1
    assert "你的首票：凑钱要挪装修款或借债，哪怕会退还也该先重谈" in talk_act1
    assert talk_act1.index("你的首票：") < talk_act1.index("第二次与男方家沟通彩礼安排的女方")
    assert "在同主题下另一户家庭中" in talk_act1
    assert "58.8万元" in talk_act1
    assert "8.8万元" in talk_act1
    assert "父亲提出" in talk_act1 or "父亲此前提出" in talk_act1
    assert talk_act1.count("<h2>你的处境</h2>") == 1
    talk_situation = talk_act1.split('<ul class="situation-points">', 1)[1].split("</ul>", 1)[0]
    assert talk_situation.count("<li>") == 3
    for detail in ("58.8万元", "不清楚他为什么", "退还给男方父母", "8.8万元", "第二次见面", "男方家还是说借不到"):
        assert detail in talk_situation
    for forbidden in ("household-female-1", "chg_1", "chg_2", "装修得以如期进行", "懂事", "28岁", "对方还是说借不到"):
        assert forbidden not in talk_act1

    # 分支 1：继续在男方家追问筹款 -> 遭遇要求「懂事」与 28 岁结婚犹豫
    talk_act2_1 = client_talk.get(
        f"/play/game/{talk_req}/act2?opt1=a1_opt1"
    ).get_data(as_text=True)
    assert "懂事" in talk_act2_1
    assert "28岁" in talk_act2_1

    # 分支 2：暂停催款回娘家问父亲 -> 不串戏到「懂事」，转为父亲底线未明的新约束
    talk_act2_2 = client_talk.get(
        f"/play/game/{talk_req}/act2?opt1=a1_opt2"
    ).get_data(as_text=True)
    assert "父亲" in talk_act2_2
    assert "懂事" not in talk_act2_2

    for opt1_id, opt2_id in (
        ("a1_opt1", "a2_1_opt1"),
        ("a1_opt1", "a2_1_opt2"),
        ("a1_opt2", "a2_2_opt1"),
        ("a1_opt2", "a2_2_opt2"),
    ):
        end_html = client_talk.get(
            f"/play/game/{talk_req}/ending?opt1={opt1_id}&opt2={opt2_id}"
        ).get_data(as_text=True)
        assert '<p class="perspective-takeaway-body">你怕婚事卡在筹钱这一步。' in end_html
        assert "你扮演「第二次与男方家沟通彩礼安排的女方」时的顾虑" in end_html
        assert "https://www.zhihu.com/question/452591842" in end_html
        assert "爸爸说要58.8w彩礼，要多了吗？" in end_html

    assert unused_model.calls == []

    custom = app.test_client()
    custom_vote = custom.post("/play/vote", data={"stance_id": "pay_first", "reason": "想了解谁负责筹钱"})
    assert custom_vote.status_code == 303
    custom_req = _extract_req_id(custom_vote.headers["Location"])
    assert custom.get(f"/play/api/status/{custom_req}").get_json()["status"] == "queued"


def test_e2e_seed_upgrade_hits_new_version_while_preserving_old_games(tmp_path: Path):
    """含旧 game_id 种子的测试库升级加载新版 seeds 后：新会话命中新版，旧会话旧局仍可续玩。"""
    db_file = tmp_path / "upgrade_test.db"
    old_seeds_dir = tmp_path / "old_seeds"
    old_seeds_dir.mkdir()

    # 1. 构造含旧 game_id 的旧种子（模拟升级前生产库状态）
    old_pay = build_preview_ready_payload(stance_id="pay_first")
    old_pay["game_id"] = "game_debut_pay_v2_9a33"
    old_pay["game"]["role"]["label"] = "旧版预热角色甲"
    old_pay["game"]["act1"]["situation"] = "双方家里准备敲定婚期。"
    (old_seeds_dir / "debut_pay_first.json").write_text(
        json.dumps(old_pay, ensure_ascii=False), encoding="utf-8"
    )

    old_talk = build_preview_ready_payload(stance_id="renegotiate")
    old_talk["game_id"] = "game_debut_talk_e2_v2"
    old_talk["game"]["role"]["label"] = "旧版预热角色乙"
    old_talk["game"]["role"]["perspective"] = "担心婚前不先凑齐约定金额会让婚事卡壳。"
    old_talk["game"]["act1"]["situation"] = "订婚临近，父母已经拿出了能出的 10 万元。"
    (old_seeds_dir / "debut_renegotiate.json").write_text(
        json.dumps(old_talk, ensure_ascii=False), encoding="utf-8"
    )

    old_app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_file),
            "SECRET_KEY": "upgrade-fixed-secret",
            "PREWARM_SEEDS_DIR": str(old_seeds_dir),
        },
        model_client=FakeModelClient([]),
        start_worker=False,
    )
    old_client = old_app.test_client()
    assert "ballot-cast-hint" not in old_client.get("/play").get_data(as_text=True)
    old_vote = old_client.post("/play/vote", data={"stance_id": "renegotiate", "reason": ""})
    old_req = _extract_req_id(old_vote.headers["Location"])
    assert "旧版预热角色乙" in old_client.get(f"/play/game/{old_req}/act1").get_data(as_text=True)
    assert old_client.post(
        f"/play/game/{old_req}/act1", data={"option_id": "opt1_divert_decor"}
    ).status_code == 303
    old_cookie = old_client.get_cookie("session")
    assert old_cookie is not None

    # 2. 用同一 SQLite 库启动新版应用（加载仓库新版 sources/seeds，使用新 game_id）
    new_app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_file),
            "SECRET_KEY": "upgrade-fixed-secret",
            "PREWARM_SEEDS_DIR": "sources/seeds",
        },
        model_client=FakeModelClient([]),
        start_worker=False,
    )

    # 新会话两侧均命中新版种子
    new_client_pay = new_app.test_client()
    v1 = new_client_pay.post("/play/vote", data={"stance_id": "pay_first", "reason": ""})
    r1 = _extract_req_id(v1.headers["Location"])
    assert "筹办婚事的男方" in new_client_pay.get(f"/play/game/{r1}/act1").get_data(as_text=True)

    new_client_talk = new_app.test_client()
    v2 = new_client_talk.post("/play/vote", data={"stance_id": "renegotiate", "reason": ""})
    r2 = _extract_req_id(v2.headers["Location"])
    assert "第二次与男方家沟通彩礼安排的女方" in new_client_talk.get(
        f"/play/game/{r2}/act1"
    ).get_data(as_text=True)

    # 旧会话带上原 Cookie 仍可从 SQLite 续玩旧局第二幕与终幕
    resumed_old = new_app.test_client()
    resumed_old.set_cookie(old_cookie.key, old_cookie.value)
    old_act1 = resumed_old.get(f"/play/game/{old_req}/act1").get_data(as_text=True)
    assert "<li>订婚临近，父母已经拿出了能出的 10 万元。</li>" in old_act1
    old_disclosure = old_act1.split("<details", 1)[1].split("</details>", 1)[0]
    assert "担心婚前不先凑齐约定金额会让婚事卡壳" in old_disclosure
    act2_old = resumed_old.get(f"/play/game/{old_req}/act2")
    assert act2_old.status_code == 200
    assert "旧版预热角色乙" in act2_old.get_data(as_text=True)
    end_old = resumed_old.post(
        f"/play/game/{old_req}/act2",
        data={"opt1": "opt1_divert_decor", "option_id": "opt2_divert_resume"},
    )
    assert end_old.status_code == 303
    assert resumed_old.get(end_old.headers["Location"]).status_code == 200

    # 3. 再次重启（幂等重导），新会话依然命中新版
    restarted_app = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(db_file),
            "SECRET_KEY": "upgrade-fixed-secret",
            "PREWARM_SEEDS_DIR": "sources/seeds",
        },
        model_client=FakeModelClient([]),
        start_worker=False,
    )
    fresh_client = restarted_app.test_client()
    v3 = fresh_client.post("/play/vote", data={"stance_id": "renegotiate", "reason": ""})
    r3 = _extract_req_id(v3.headers["Location"])
    assert "第二次与男方家沟通彩礼安排的女方" in fresh_client.get(
        f"/play/game/{r3}/act1"
    ).get_data(as_text=True)

