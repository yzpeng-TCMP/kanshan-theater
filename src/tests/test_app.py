"""应用主入口与健康检查测试（SQLite WAL 默认模式 + 预览模式）。"""

from pathlib import Path

from app import create_app


def test_healthz_and_index_sqlite_default(tmp_path: Path):
    db_file = tmp_path / "standpoint.db"
    app = create_app({"TESTING": True, "DB_PATH": str(db_file)}, start_worker=False)
    client = app.test_client()

    health = client.get("/healthz")
    assert health.status_code == 200
    payload = health.get_json()
    assert payload["ok"] is True
    assert payload["mode"] == "sqlite-wal"
    assert payload["db"]["ok"] is True
    assert payload["db"]["journal_mode"] == "wal"

    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert "逆转辩驳-看山小剧场" in html
    assert "高额彩礼" in html
    assert "/play" in html
    assert "theater-mode" in html
    assert "cover_capsule.png" in html
    assert "分歧总是存在的，但人们从未放弃过互相理解的尝试" in html
    assert "支持带入有明确分歧的知乎问题" in html
    assert "进入小剧场开始体验" in html

    css = client.get("/static/style.css")
    assert css.status_code == 200


def test_healthz_preview_mode():
    app = create_app({"TESTING": True, "PREVIEW_MODE": True})
    client = app.test_client()

    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.get_json() == {"ok": True, "mode": "preview"}
