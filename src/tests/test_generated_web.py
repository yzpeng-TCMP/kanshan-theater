"""《立场人生》C 路玩家网页：样例契约校验、两幕分叉页面流、缺口与错误页 Flask 测试。"""

from __future__ import annotations

import re
from pathlib import Path

from flask import Flask

from app import create_app
from generation.presets import GAP_EXAMPLE_01_INPUT
from generation.validators import validate_input_package, validate_output_contract
from player_web import create_generated_blueprint
from player_web.blueprint import PreviewSubmission
from player_web.preview_samples import (
    HIGH_BRIDE_PRICE_BALLOT_QUESTION,
    build_preview_error_payload,
    build_preview_gap_payload,
    build_preview_ready_payload,
    get_preview_input_for_stance,
)
from player_web.view_models import build_act1_view, build_act2_view, build_ending_view


def _extract_req_id_from_location(location: str) -> str:
    match = re.search(r"/(?:waiting|result|act1)/([^/?]+)", location)
    assert match is not None, f"unexpected redirect location: {location}"
    return match.group(1)


def test_preview_samples_strictly_pass_schema_v1_and_domain_validation():
    for stance_id in ("pay_first", "renegotiate"):
        input_pkg = get_preview_input_for_stance(stance_id)
        normalized, in_errs = validate_input_package(input_pkg)
        assert in_errs == []
        assert normalized is not None

        payload = build_preview_ready_payload(stance_id=stance_id)
        assert validate_output_contract(payload, normalized) == []

    gap_in, gap_in_errs = validate_input_package(GAP_EXAMPLE_01_INPUT)
    assert gap_in_errs == []
    assert gap_in is not None
    gap_out = build_preview_gap_payload()
    assert validate_output_contract(gap_out, gap_in) == []

    for code in (
        "configuration_error",
        "timeout",
        "rate_limited",
        "provider_unavailable",
        "invalid_output",
    ):
        err_out = build_preview_error_payload(code)
        err_in = get_preview_input_for_stance("pay_first", request_id="preview-error-01")
        assert validate_output_contract(err_out, err_in) == []


def test_static_css_and_ballot_page_render_cleanly():
    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    # 原有 /healthz 与 / 保持可用
    assert client.get("/healthz").get_json() == {
        "ok": True,
        "mode": "preview",
    }
    home_html = client.get("/").get_data(as_text=True)
    assert "进入小剧场开始体验" in home_html
    assert "theater-cta-btn" in home_html
    assert "cover_capsule.png" in home_html
    assert "分歧总是存在的，但人们从未放弃过互相理解的尝试" in home_html

    css_resp = client.get("/static/generated/generated.css")
    assert css_resp.status_code == 200
    css_text = css_resp.get_data(as_text=True)
    assert "min-height: 44px" in css_text

    ballot_resp = client.get("/play")
    assert ballot_resp.status_code == 200
    html = ballot_resp.get_data(as_text=True)
    assert "测试样例预览（未实时调用模型）" in html
    assert "本场演出讨论的问题是：" in html
    assert "18.8万的彩礼真的很过分吗？" in html
    assert "https://www.zhihu.com/question/1905619148186317842" in html
    assert "你的选择是？" in html
    assert "开演后小剧场会反转视角" in html
    assert "既然说好会回礼退还，婚前就该按约定先凑齐" in html
    assert "凑钱要挪装修款或借债，哪怕会退还也该先重谈" in html
    assert "我这样选，是因为……" in html
    assert "首演理由留空即可开演；填写后，AI 会按你的困惑重新编排" in html


def test_blank_reason_submission_and_invalid_vote_handling():
    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    # 1. 未选立场被拒收
    bad_resp = client.post("/play/vote", data={"reason": "只写理由不选立场"})
    assert bad_resp.status_code == 400
    assert "请先选一项，再换位入戏" in bad_resp.get_data(as_text=True)

    # 2. 理由留空可正常提交并进入等待页
    vote_resp = client.post(
        "/play/vote",
        data={"stance_id": "pay_first", "reason": "   \n ", "preview_mode": "ready"},
    )
    assert vote_resp.status_code == 303
    req_id = _extract_req_id_from_location(vote_resp.headers["Location"])

    wait_resp = client.get(f"/play/waiting/{req_id}")
    assert wait_resp.status_code == 200
    wait_html = wait_resp.get_data(as_text=True)
    assert "查看已准备好的演练结果" in wait_html
    assert "开演后，你会换到一位当事人的位置做决定" in wait_html
    assert f"/play/api/status/{req_id}" in wait_html
    assert "AI 正在生成后续剧目" in wait_html
    assert "演员排练中，请稍等……" in wait_html
    assert "AI 正在根据你的选择编排并复核两幕剧目" in wait_html
    assert "请勿关闭页面，开演后后续幕次将直接切换，刷新也不会重复生成" in wait_html
    assert 'data-is-preview="1"' in wait_html
    assert "已候场 00 秒" in wait_html
    assert "预计约 30 秒" not in wait_html
    assert "半分钟" not in wait_html
    assert "本场排练稍久，仍在正常准备中" in wait_html
    assert "两幕与 4 条路径" not in wait_html

    status_json = client.get(f"/play/api/status/{req_id}").get_json()
    assert status_json["ok"] is True
    assert status_json["status"] == "ready"
    assert status_json["next_url"].endswith(f"/play/result/{req_id}")


def test_waiting_page_real_mode_pending_and_terminal_transition():
    class _StubRealBackend:
        is_preview = False

        def __init__(self) -> None:
            self.status = "queued"
            self.ready_payload = build_preview_ready_payload(
                stance_id="pay_first", request_id="real_req_01"
            )

        def get_ballot_question(self):
            return HIGH_BRIDE_PRICE_BALLOT_QUESTION

        def register_vote(self, *, stance_id: str, reason, preview_mode: str = "ready") -> str:
            return "real_req_01"

        def get_submission(self, req_id: str):
            if req_id != "real_req_01":
                return None
            if self.status in ("queued", "running", "pending"):
                outcome = {"status": self.status}
                sources_by_id = {}
            else:
                outcome = self.ready_payload
                sources_by_id = {s["id"]: s for s in self.ready_payload["sources"]}
            return PreviewSubmission(
                request_id=req_id,
                question=HIGH_BRIDE_PRICE_BALLOT_QUESTION,
                vote={"stance_id": "pay_first", "reason": None},
                outcome=outcome,
                sources_by_id=sources_by_id,
                preview_mode="ready",
            )

        def retry_submission(self, req_id: str):
            return req_id

    project_root = Path(__file__).resolve().parent.parent
    backend = _StubRealBackend()
    app = Flask(
        __name__,
        template_folder=str(project_root / "templates"),
        static_folder=str(project_root / "static"),
    )
    app.secret_key = "test-secret"
    app.config["TESTING"] = True
    app.register_blueprint(create_generated_blueprint(backend=backend))

    @app.get("/")
    def index():
        return "home"

    client = app.test_client()

    # queued 态明确展示排队状态，且不含固定预估秒数
    wait_resp = client.get("/play/waiting/real_req_01")
    assert wait_resp.status_code == 200
    wait_html = wait_resp.get_data(as_text=True)
    assert 'data-is-preview="0"' in wait_html
    assert 'data-initial-status="queued"' in wait_html
    assert 'data-poll-url="/play/api/status/real_req_01"' in wait_html
    assert 'data-ready-transition-slot="enter_act1"' in wait_html
    assert "排队候场中" in wait_html
    assert "正在排队候场，请稍等……" in wait_html
    assert "预计约 30 秒" not in wait_html
    assert "半分钟" not in wait_html
    assert "刷新查看生成进度" in wait_html

    queued_status = client.get("/play/api/status/real_req_01").get_json()
    assert queued_status["ok"] is True
    assert queued_status["status"] == "queued"
    assert queued_status["next_url"].endswith("/play/waiting/real_req_01")

    # 切入 running 态区分排队与生成
    backend.status = "running"
    running_html = client.get("/play/waiting/real_req_01").get_data(as_text=True)
    assert "AI 正在生成后续剧目" in running_html
    assert "演员排练中，请稍等……" in running_html

    # 仍在 running 时手动点结果入口，安全回跳等待页而非崩溃
    still_waiting = client.get("/play/result/real_req_01")
    assert still_waiting.status_code == 302
    assert still_waiting.headers["Location"].endswith("/play/waiting/real_req_01")

    # 进入 ready 终态后，状态接口指向 result，访问 result 进入第一幕
    backend.status = "ready"
    ready_status = client.get("/play/api/status/real_req_01").get_json()
    assert ready_status["ok"] is True
    assert ready_status["status"] == "ready"
    assert ready_status["next_url"].endswith("/play/result/real_req_01")

    go_act1 = client.get("/play/result/real_req_01")
    assert go_act1.status_code == 302
    assert go_act1.headers["Location"].endswith("/play/game/real_req_01/act1")


def test_act1_and_act2_branch_divergence_composite_role_and_no_spoilers():
    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()
    custom_reason = "我想看看对方到底担心婚后哪里没保障。"

    vote_resp = client.post(
        "/play/vote",
        data={
            "stance_id": "pay_first",
            "reason": custom_reason,
            "preview_mode": "ready",
        },
    )
    req_id = _extract_req_id_from_location(vote_resp.headers["Location"])

    # 第一幕：明确扮演角色提示、玩家行动口吻、自述/推演/设定标注，且不提前剧透第二幕结果
    act1_resp = client.get(f"/play/game/{req_id}/act1")
    assert act1_resp.status_code == 200
    act1_html = act1_resp.get_data(as_text=True)
    assert "本场演出，你要扮演的是：" in act1_html
    assert "此刻由你来演，第一幕你会怎么选？" in act1_html
    assert "后续第二幕将承接这次选择带来的变化" not in act1_html
    assert "综合角色" in act1_html
    assert "本角色综合三位女方当事人的公开自述编排" in act1_html
    assert "当事人自述" in act1_html
    assert "演练设定" in act1_html
    # 依据去重折叠，不重复渲染同一条主张文本两次
    assert "data-claims-disclosure" in act1_html
    assert act1_html.count("女方家曾提出 58.8 万元彩礼") == 1
    assert "opt1_clarify" in act1_html
    assert "opt1_defer" in act1_html
    # 顺序：我是谁 -> 你的处境 -> 我怎么选
    assert act1_html.index("本场演出，你要扮演的是：") < act1_html.index("<h2>你的处境</h2>")
    assert act1_html.index("<h2>你的处境</h2>") < act1_html.index("此刻由你来演，第一幕你会怎么选？")
    assert "角色顾虑" not in act1_html
    assert "此刻面对的处境" not in act1_html
    assert "你保住了不在模糊状态下仓促签约或借债成婚的底线" not in act1_html
    assert "婚期如期推进" not in act1_html

    # 校验视图模型本身也不含第二幕或结局字段，且合并去重正确
    ready_payload = build_preview_ready_payload(stance_id="pay_first")
    q = get_preview_input_for_stance("pay_first")["question"]
    v = {"stance_id": "pay_first", "reason": custom_reason}
    act1_vm = build_act1_view(q, v, ready_payload, request_id=req_id)
    assert "change" not in act1_vm["act1"]["options"][0]
    assert "act2" not in act1_vm["act1"]["options"][0]
    assert [c["id"] for c in act1_vm["act1"]["merged_claims"]] == [
        "c_f1",
        "c_f2",
        "c_f3",
        "c_f6",
    ]
    assert [k["kind"] for k in act1_vm["act1"]["claim_kinds"]] == ["reported", "setting"]

    # 多来源终幕按实际引用匹配最相关知乎原文
    end_vm_hold = build_ending_view(
        q, v, ready_payload, "opt1_clarify", "opt2_clarify_hold", request_id=req_id
    )
    end_vm_stretch = build_ending_view(
        q, v, ready_payload, "opt1_defer", "opt2_defer_stretch", request_id=req_id
    )
    assert end_vm_hold is not None and end_vm_hold["featured_source"]["id"] == "e2"
    assert end_vm_stretch is not None and end_vm_stretch["featured_source"]["id"] == "e4"

    # 走第一条分支：opt1_clarify -> change -> act2 -> 结局1 & 结局2
    choose_b1 = client.post(
        f"/play/game/{req_id}/act1", data={"option_id": "opt1_clarify"}
    )
    assert choose_b1.status_code == 303
    act2_b1_html = client.get(choose_b1.headers["Location"]).get_data(as_text=True)
    assert "接下来，你怎么做？" in act2_b1_html
    act2_copy = act2_b1_html.split('<div class="act2-situation">', 1)[1].split("</div>", 1)[0]
    assert act2_b1_html.count("<h2>你的处境</h2>") == 1
    assert act2_copy.count("<p>") == 2
    assert "打乱了原定的结婚时间表" in act2_b1_html
    assert "第二次见面你再次说明彩礼会退还男方父母" in act2_b1_html
    assert "opt2_clarify_hold" in act2_b1_html
    assert "opt2_defer_retalk" not in act2_b1_html
    assert "你保住了不在模糊状态下仓促签约或借债成婚的底线" not in act2_b1_html

    act2_vm = build_act2_view(q, v, ready_payload, "opt1_clarify", request_id=req_id)
    assert act2_vm is not None
    assert "ending" not in act2_vm["act2"]["options"][0]

    # 走第二条分支：opt1_defer -> 显著不同的 change 与 constraint
    choose_b2 = client.post(
        f"/play/game/{req_id}/act1", data={"option_id": "opt1_defer"}
    )
    act2_b2_html = client.get(choose_b2.headers["Location"]).get_data(as_text=True)
    assert "婚期如期推进" in act2_b2_html
    assert "婚后进入怀孕辞职或收入暂时中断的阶段" in act2_b2_html
    assert "opt2_defer_retalk" in act2_b2_html
    assert "opt2_clarify_hold" not in act2_b2_html

    # 完成四条路径的结局与复盘页校验
    for opt1_id, opt2_id, expected_phrase, expected_url in (
        (
            "opt1_clarify",
            "opt2_clarify_hold",
            "你保住了不在模糊状态下仓促签约或借债成婚的底线",
            "https://www.zhihu.com/question/452591842",
        ),
        (
            "opt1_clarify",
            "opt2_clarify_rework",
            "把争议焦点从单纯的彩礼总额拉回到婚后谁能支取应急款",
            "https://zhuanlan.zhihu.com/p/376830879",
        ),
        (
            "opt1_defer",
            "opt2_defer_retalk",
            "迫使家庭正视收入中断期必须有人承担产检与日常现金流的问题",
            "https://www.zhihu.com/question/1915861316435935525",
        ),
        (
            "opt1_defer",
            "opt2_defer_stretch",
            "短期内维持了表面和气，但手头现金持续吃紧",
            "https://zhuanlan.zhihu.com/p/376830879",
        ),
    ):
        step2_resp = client.post(
            f"/play/game/{req_id}/act2",
            data={"opt1": opt1_id, "option_id": opt2_id},
        )
        assert step2_resp.status_code == 303
        end_html = client.get(step2_resp.headers["Location"]).get_data(as_text=True)
        assert end_html.count(expected_phrase) == 1
        assert '<h1 id="ending-result">后续</h1>' in end_html
        assert 'href="#ending-result">回看后续</a>' in end_html
        assert custom_reason in end_html
        assert "既然说好会回礼退还，婚前就该按约定先凑齐" in end_html
        assert "<strong>未知的幕后情况</strong>" in end_html
        assert "<h2>首票与原问题</h2>" in end_html
        assert "保留为未知" not in end_html
        assert "看到了对方的顾虑" not in end_html
        assert "你扮演「正在谈婚论嫁、同时盘算婚后保障的女方」时的顾虑" in end_html
        assert '<p class="perspective-takeaway-body">你担心' in end_html
        assert "data-featured-source" in end_html
        assert "相关知乎原文" in end_html
        assert end_html.index("data-featured-source") < end_html.index("演出回放")
        assert "演出回放" in end_html
        assert "replay-connector" in end_html
        assert "本路径用到的关键顾虑、自述与推演" in end_html
        assert "<h2>知乎原文</h2>" in end_html
        assert expected_url in end_html
        assert "打开原回答 / 原文链接" in end_html


def test_opposite_stance_renegotiate_and_empty_reason_ending_replay():
    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    vote_resp = client.post(
        "/play/vote",
        data={"stance_id": "renegotiate", "reason": "", "preview_mode": "ready"},
    )
    req_id = _extract_req_id_from_location(vote_resp.headers["Location"])

    act1_html = client.get(f"/play/game/{req_id}/act1").get_data(as_text=True)
    assert "你的首票：凑钱要挪装修款或借债，哪怕会退还也该先重谈" in act1_html
    # 第一幕严格不提前剧透订婚当天退回 16 万元的事实
    assert "16 万元" not in act1_html

    end_resp = client.get(
        f"/play/game/{req_id}/ending?opt1=opt1_divert_decor&opt2=opt2_divert_resume"
    )
    assert end_resp.status_code == 200
    end_html = end_resp.get_data(as_text=True)
    assert "你投首票时未填写理由" in end_html
    assert "https://www.zhihu.com/question/2018156788000798206/answer/2083212829167973263" in end_html


def test_gap_page_and_error_pages_without_api_key(monkeypatch):
    for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "MODEL_NAME"):
        monkeypatch.delenv(key, raising=False)

    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    # 1. 材料缺口直接预览页 + 投票进缺口页
    gap_direct = client.get("/play/preview/gap")
    assert gap_direct.status_code == 200
    gap_html = gap_direct.get_data(as_text=True)
    assert "缺少视角顾虑依据（perspective）" in gap_html
    assert "还缺当事人谈到婚前是谁提出金额、为什么当时希望给足的材料" in gap_html
    assert "https://zhuanlan.zhihu.com/p/376830879" in gap_html

    vote_gap = client.post(
        "/play/vote",
        data={
            "stance_id": "renegotiate",
            "reason": "为什么有人会在婚前坚持具体金额",
            "preview_mode": "gap",
        },
    )
    req_gap = _extract_req_id_from_location(vote_gap.headers["Location"])
    gap_res = client.get(f"/play/result/{req_gap}").get_data(as_text=True)
    assert "为什么有人会在婚前坚持具体金额" in gap_res
    assert "insufficient_material" in gap_res

    # 2. 无环境变量下访问 configuration_error 页优雅展示，不崩溃白屏
    vote_cfg = client.post(
        "/play/vote",
        data={
            "stance_id": "pay_first",
            "reason": "保留这段首票理由",
            "preview_mode": "configuration_error",
        },
    )
    req_cfg = _extract_req_id_from_location(vote_cfg.headers["Location"])
    cfg_html = client.get(f"/play/result/{req_cfg}").get_data(as_text=True)
    assert "configuration_error" in cfg_html
    assert "OPENAI_API_KEY" in cfg_html
    assert "保留这段首票理由" in cfg_html
    assert "重试本次生成" not in cfg_html

    # 3. 可重试 timeout 错误页包含重试按钮且重试可流转
    vote_to = client.post(
        "/play/vote",
        data={
            "stance_id": "pay_first",
            "reason": "",
            "preview_mode": "timeout",
        },
    )
    req_to = _extract_req_id_from_location(vote_to.headers["Location"])
    to_html = client.get(f"/play/result/{req_to}").get_data(as_text=True)
    assert "错误码：timeout" in to_html
    assert "重试本次生成" in to_html

    retry_resp = client.post(f"/play/retry/{req_to}")
    assert retry_resp.status_code == 303
    after_retry = client.get(f"/play/result/{req_to}")
    assert after_retry.status_code == 302
    assert after_retry.headers["Location"].endswith(f"/play/game/{req_to}/act1")
