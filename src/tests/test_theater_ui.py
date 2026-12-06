"""模拟小剧场美化、幕布拉开动画、GIF 转场插播与美工素材接口测试。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from flask import Flask

from app import create_app
from player_web import create_generated_blueprint, resolve_theater_assets


def _extract_req_id(location: str) -> str:
    match = re.search(r"/(?:waiting|result|act1)/([^/?]+)", location)
    assert match is not None
    return match.group(1)


def test_default_theater_assets_and_static_files():
    resolved = resolve_theater_assets()
    assert resolved["summary"]["stage_total"] == 8
    assert resolved["summary"]["transitions_total"] == 3

    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    css_resp = client.get("/static/generated/theater.css")
    assert css_resp.status_code == 200
    css_text = css_resp.get_data(as_text=True)
    assert "theaterCurtainLeft" in css_text
    assert "theaterThinkingBreath" in css_text
    assert ".waiting-overtime[hidden]" in css_text
    assert ".ballot-prompt" in css_text
    assert "font-size: 25px" in css_text
    assert ".import-card-title" in css_text
    assert "min-height: 44px" in css_text

    js_resp = client.get("/static/generated/theater.js")
    assert js_resp.status_code == 200
    js_text = js_resp.get_data(as_text=True)
    assert "data-transition-slot" in js_text
    assert "initWaitingMonitor" in js_text
    assert "applyWaitingStatus" in js_text
    assert "排队候场中" in js_text
    assert "预计约 30 秒" not in js_text
    assert "POLL_INTERVAL_MS = 2500" in js_text
    assert "幕布即将拉开，马上开演！" in js_text
    assert "insufficient_material" in js_text

    manifest_resp = client.get("/play/api/theater-manifest")
    assert manifest_resp.status_code == 200
    manifest_json = manifest_resp.get_json()
    assert manifest_json["ok"] is True
    assert set(manifest_json["transitions"].keys()) == {
        "enter_act1",
        "enter_act2",
        "enter_ending",
    }

    slots_resp = client.get("/play/preview/theater-slots")
    assert slots_resp.status_code == 200
    slots_html = slots_resp.get_data(as_text=True)
    assert "proscenium_top" in slots_html
    assert "enter_act2" in slots_html
    assert "试看 enter_act2 转场效果" in slots_html


def test_curtain_and_transition_hooks_across_acts():
    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    # 带题页：有舞台横幅与剧场样式，但无全屏开演幕布遮挡表单
    ballot_html = client.get("/play").get_data(as_text=True)
    assert "theater-mode" in ballot_html
    assert "theater-proscenium" in ballot_html
    assert "data-curtain-overlay" not in ballot_html

    vote_resp = client.post(
        "/play/vote",
        data={"stance_id": "pay_first", "reason": "", "preview_mode": "ready"},
    )
    req_id = _extract_req_id(vote_resp.headers["Location"])

    # 等待页：进入第一幕的链接挂载 enter_act1 转场槽位，并包含候场计时与排练提示
    wait_html = client.get(f"/play/waiting/{req_id}").get_data(as_text=True)
    assert 'data-transition-slot="enter_act1"' in wait_html
    assert "data-waiting-monitor" in wait_html
    assert 'data-ready-transition-slot="enter_act1"' in wait_html
    assert "演员排练中，请稍等……" in wait_html
    assert "data-curtain-overlay" not in wait_html

    # 第一幕：带幕布拉开动画，行动按钮挂载 enter_act2 转场槽位
    act1_html = client.get(f"/play/game/{req_id}/act1").get_data(as_text=True)
    assert "data-curtain-overlay" in act1_html
    assert "第一幕 · 幕启" in act1_html
    assert 'data-transition-slot="enter_act2"' in act1_html
    assert "theater-transition-overlay" in act1_html

    # 第二幕：带幕布拉开动画，行动按钮挂载 enter_ending 转场槽位
    act2_html = client.get(
        f"/play/game/{req_id}/act2?opt1=opt1_clarify"
    ).get_data(as_text=True)
    assert "data-curtain-overlay" in act2_html
    assert "第二幕 · 幕启" in act2_html
    assert 'data-transition-slot="enter_ending"' in act2_html

    # 结局页：带终幕谢幕动画
    ending_html = client.get(
        f"/play/game/{req_id}/ending?opt1=opt1_clarify&opt2=opt2_clarify_hold"
    ).get_data(as_text=True)
    assert "data-curtain-overlay" in ending_html
    assert "终幕 · 谢幕复盘" in ending_html


def test_artist_dropped_images_and_gifs_auto_detected_safely(tmp_path: Path):
    static_dir = tmp_path / "static"
    theater_dir = static_dir / "generated" / "theater"
    (theater_dir / "stage").mkdir(parents=True)
    (theater_dir / "transitions").mkdir(parents=True)

    # 放入模拟的美工静态图与 GIF 文件（包含非默认扩展名自动探测）
    (theater_dir / "stage" / "proscenium_top.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'></svg>",
        encoding="utf-8",
    )
    (theater_dir / "stage" / "curtain_left.png").write_bytes(b"fake-png")
    (theater_dir / "stage" / "ticket_emblem.webp").write_bytes(b"fake-webp")
    (theater_dir / "transitions" / "enter_act2.gif").write_bytes(b"GIF89a")

    # 写入含路径穿越的恶意 manifest，验证不会被读取到工作区之外
    (theater_dir / "manifest.json").write_text(
        json.dumps(
            {
                "stage": {
                    "stage_bg": {"file": "../../../../etc/passwd"},
                },
                "transitions": {
                    "enter_act2": {"duration_ms": 1600, "caption": "自定义换幕字幕"}
                },
            }
        ),
        encoding="utf-8",
    )

    resolved = resolve_theater_assets(static_dir)
    assert resolved["stage"]["proscenium_top"]["exists"] is True
    assert resolved["stage"]["curtain_left"]["exists"] is True
    assert resolved["stage"]["ticket_emblem"]["exists"] is True
    assert resolved["stage"]["stage_bg"]["exists"] is False
    assert resolved["transitions"]["enter_act2"]["exists"] is True
    assert resolved["transitions"]["enter_act2"]["duration_ms"] == 1600

    # 挂到独立 Flask 测试实例上验证真实 HTML 渲染出素材 URL
    project_templates = Path(__file__).resolve().parent.parent / "templates"
    app = Flask(
        __name__,
        template_folder=str(project_templates),
        static_folder=str(static_dir),
    )
    app.secret_key = "test-secret"
    app.config["TESTING"] = True
    app.register_blueprint(create_generated_blueprint())

    @app.get("/")
    def index():
        return "home"

    client = app.test_client()

    ballot_html = client.get("/play").get_data(as_text=True)
    assert "/static/generated/theater/stage/proscenium_top.svg" in ballot_html
    assert "/static/generated/theater/stage/ticket_emblem.webp" in ballot_html

    vote_resp = client.post(
        "/play/vote",
        data={"stance_id": "pay_first", "reason": "", "preview_mode": "ready"},
    )
    req_id = _extract_req_id(vote_resp.headers["Location"])

    act1_html = client.get(f"/play/game/{req_id}/act1").get_data(as_text=True)
    assert "/static/generated/theater/stage/curtain_left.png" in act1_html
    assert "/static/generated/theater/transitions/enter_act2.gif" in act1_html
    match = re.search(
        r'<script type="application/json" id="theater-transitions-data">(.*?)</script>',
        act1_html,
        re.S,
    )
    assert match is not None
    transitions_json = json.loads(match.group(1))
    assert transitions_json["enter_act2"]["caption"] == "自定义换幕字幕"
    assert transitions_json["enter_act2"]["url"] == "/static/generated/theater/transitions/enter_act2.gif"
