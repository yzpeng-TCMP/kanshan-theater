# -*- coding: utf-8 -*-
"""HTTP 验收测试：从实际入口启动服务，验证 API 与静态页面。"""

import json
import threading
import urllib.error
import urllib.request

import pytest

import server


@pytest.fixture()
def base_url(monkeypatch):
    for key in ("DEMO_LLM_BASE_URL", "DEMO_LLM_API_KEY", "DEMO_LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    httpd = server.create_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    yield "http://%s:%d" % (host, port)
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=3)


def request(base_url, path, payload=None, method=None):
    url = base_url + path
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as response:
        body = response.read().decode("utf-8")
        return response.status, body


def json_request(base_url, path, payload=None):
    status, body = request(base_url, path, payload)
    return status, json.loads(body)


def test_health(base_url):
    status, data = json_request(base_url, "/api/health")
    assert status == 200
    assert data["ok"] is True
    assert data["model_configured"] is False
    assert data["mode"] == "rule"
    assert data["corpus_version"]


def test_index_page(base_url):
    status, body = request(base_url, "/")
    assert status == 200
    assert "这两个数能比吗" in body
    assert "/static/app.js" in body


def test_static_assets(base_url):
    for path, marker in [
        ("/static/style.css", "按钮"),
        ("/static/app.js", "renderTurn"),
    ]:
        status, body = request(base_url, path)
        assert status == 200
        assert marker in body


def test_unknown_path_404(base_url):
    with pytest.raises(urllib.error.HTTPError) as info:
        request(base_url, "/api/nope")
    assert info.value.code == 404


def test_corpus_public_shape(base_url):
    status, data = json_request(base_url, "/api/corpus")
    assert status == 200
    assert set(data["sources"]) == {"A", "B", "C"}
    assert len(data["sample_queries"]) == 6
    assert data["sample_draft"]
    assert data["sample_draft_clean"]
    assert len(data["campus"]["questions"]) == 3
    # 迁移题的答案不应随题面下发
    for question in data["campus"]["questions"]:
        assert "answer" not in question
        assert "basis" not in question
    # 材料摘录应带来源链接状态
    assert data["sources"]["A"]["url"].startswith("http")
    assert data["sources"]["B"]["status"] == "link_broken"


def test_analyze_answer(base_url):
    status, data = json_request(
        base_url,
        "/api/analyze",
        {"query": "2024 年深圳全市轨道交通客运量是多少？"},
    )
    assert status == 200
    assert data["turn"] == "answer"
    assert data["answer"]["headline"] == "30.97"
    assert data["model_configured"] is False


def test_analyze_clarify_with_assumption(base_url):
    status, data = json_request(base_url, "/api/analyze", {"query": "深圳地铁 2024 年客流"})
    assert data["turn"] == "clarify"
    assert [option["value"] for option in data["clarify"]["options"]] == ["city", "operator"]

    status, data = json_request(
        base_url,
        "/api/analyze",
        {"query": "深圳地铁 2024 年客流", "assumption": "operator"},
    )
    assert data["turn"] == "answer"
    assert data["answer"]["headline"] == "28.54"


def test_analyze_assumption_chain(base_url):
    status, data = json_request(
        base_url,
        "/api/analyze",
        {"query": "2024 年深圳地铁有多少人坐过？", "assumptions": ["trips", "operator"]},
    )
    assert data["turn"] == "answer"
    assert data["answer"]["headline"] == "28.54"
    assert data["parsed"]["assumption_label"]


def test_analyze_insufficient(base_url):
    status, data = json_request(
        base_url, "/api/analyze", {"query": "2025 年深圳地铁客运量是多少？"}
    )
    assert data["turn"] == "insufficient"
    assert data["parsed"]["year"] == 2025
    assert data["insufficient"]["missing"]


def test_analyze_compare(base_url):
    status, data = json_request(base_url, "/api/analyze", {"query": "这两个数能比吗？"})
    assert data["turn"] == "compare"
    assert data["compare"]["difference"]["value"] == "2.43"


def test_analyze_bad_request(base_url):
    with pytest.raises(urllib.error.HTTPError) as info:
        request(base_url, "/api/analyze", {"query": 123})
    assert info.value.code == 400
    assert "query" in info.value.read().decode("utf-8")


def test_draft_endpoint(base_url):
    status, data = json_request(
        base_url,
        "/api/draft",
        {"text": "2024 年深圳地铁累计客运量 30.97 亿人次。"},
    )
    assert status == 200
    assert data["turn"] == "draft"
    assert data["draft"]["annotations"]
    assert any("主语" in item["title"] for item in data["draft"]["annotations"])


def test_transfer_endpoint(base_url):
    status, data = json_request(
        base_url,
        "/api/transfer/check",
        {"q1_increment": "250", "q1_growth": "25", "q2": "B", "q3": "C"},
    )
    assert status == 200
    assert data["score"] == "3/3"


def test_method_notes_do_not_leak_secrets(base_url):
    status, body = request(base_url, "/")
    assert "DEMO_LLM_API_KEY" in body  # 仅在说明文字里出现变量名
    assert "Bearer " not in body
