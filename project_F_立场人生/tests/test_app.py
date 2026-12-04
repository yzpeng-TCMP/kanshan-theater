"""生成版入口骨架的最小冒烟测试。"""

from app import create_app


def test_healthz_and_index():
    app = create_app({"TESTING": True})
    client = app.test_client()

    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.get_json() == {"ok": True, "mode": "generation-skeleton"}

    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    assert "立场人生" in html
    assert "高额彩礼" in html

    css = client.get("/static/style.css")
    assert css.status_code == 200
