"""背对背讲图 Demo · HTTP 接口验收测试（Python 标准库 unittest，无第三方依赖）。

自行起一个真实子进程服务（127.0.0.1 + 空闲临时端口，不占用 8787/8790）：

    ZJ_MODEL_FAKE=1 ZJ_MODEL_NAME=fake-model \
    ZJ_MODEL_BASE_URL=http://fake.local/v1 \
    python3 app.py --port <空闲端口> --debug

`ZJ_MODEL_FAKE=1` 让 model_client 走测试替身：真实记录发往模型的请求正文，
但不发起网络请求，因此隔离验收不需要 Key、也不会联网。

覆盖范围对应验收任务 2：
- /api/health、/api/round 不含目标身份/揭晓标签（speaker_target.series 按修订契约可下发）；
- /api/analyze 多解 → 补句唯一 → 改稿零匹配；追问第二次 429；空文本 400；无会话 409；
- /api/reveal 四种 outcome；/api/demo/round 固定目标 + 三步状态 ambiguous/unique/zero；
- 手动模式 manual_facts 能筛出唯一/零匹配；
- 隔离四组（目标 A/B × 顺序 AB/BA）四次模型请求正文逐字相同、无目标/顺序/数列信息，
  且剩余候选映射回图 key 后一致；
- GET / 返回 200 且 text/html（不断言前端具体内容）。

运行：
    cd project_J_背对背讲图/demo
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

DEMO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if DEMO_DIR not in sys.path:
    sys.path.insert(0, DEMO_DIR)

import engine  # noqa: E402  （路径在上方注入）

FAKE_MODEL_ENV = {
    "ZJ_MODEL_FAKE": "1",
    "ZJ_MODEL_NAME": "fake-model",
    "ZJ_MODEL_BASE_URL": "http://fake.local/v1",
}
FORBIDDEN_PORT = (8787, 8790)  # Lead/前端队友在用
STARTUP_TIMEOUT = 10.0

REVEAL_LABELS = [
    "晚反超",
    "早反超",
    "B 晚达峰",
    "B 早达峰",
    "A 降幅更大",
    "B 降幅更大",
]
REVEAL_ONLY_FIELDS = ("target_key", "target_slot", "target_label", "reveal_label")
SLOTS = ("甲", "乙")


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def series_serializations(series):
    values = [int(v) for v in series]
    return [
        json.dumps(values),
        json.dumps(values, separators=(",", ":")),
        ",".join(str(v) for v in values),
        ", ".join(str(v) for v in values),
        " → ".join(str(v) for v in values),
        "、".join(str(v) for v in values),
    ]


def assert_no_identity_leak(test_case, raw, context):
    """扫描响应全文：不得出现揭晓标签，也不得出现揭晓接口专有字段。"""
    for label in REVEAL_LABELS:
        test_case.assertNotIn(label, raw, f"{context} 泄漏揭晓标签 {label}")
    for field in REVEAL_ONLY_FIELDS:
        test_case.assertNotIn(field, raw, f"{context} 泄漏字段 {field}")


class ServerProcessTest(unittest.TestCase):
    """起真实子进程服务；类级共享，退出时必须杀掉进程。"""

    server = None
    process = None
    base_url = ""
    log_path = ""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = dict(os.environ)
        for name in list(env):
            if name.startswith("ZJ_MODEL_"):
                env.pop(name, None)  # 只保留测试固定的 fake 配置，避免继承真实 Key
        env.update(FAKE_MODEL_ENV)
        cls.log_path = tempfile.mktemp(prefix="zj_qa_server_", suffix=".log")
        last_error = ""
        try:
            for _attempt in range(3):
                port = free_port()
                if port in FORBIDDEN_PORT:
                    continue
                log_file = open(cls.log_path, "ab")
                process = subprocess.Popen(
                    [sys.executable, "app.py", "--port", str(port), "--debug"],
                    cwd=DEMO_DIR,
                    env=env,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                )
                log_file.close()
                base_url = f"http://127.0.0.1:{port}"
                deadline = time.time() + STARTUP_TIMEOUT
                started = False
                while time.time() < deadline:
                    if process.poll() is not None:
                        break
                    if cls._healthy(base_url):
                        started = True
                        break
                    time.sleep(0.05)
                if started:
                    cls.process = process
                    cls.base_url = base_url
                    cls.opener, cls.jar = cls._new_opener()
                    return
                last_error = f"端口 {port} 启动失败"
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            raise RuntimeError(
                f"测试服务启动失败：{last_error}\n--- 服务日志 ---\n{cls._read_log()[-3000:]}"
            )
        except Exception:
            if cls.process is not None:
                cls._terminate(cls.process)
                cls.process = None
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            if cls.process is not None:
                cls._terminate(cls.process)
                cls.process = None
        finally:
            try:
                if cls.log_path and os.path.exists(cls.log_path):
                    os.remove(cls.log_path)
            except OSError:
                pass
            super().tearDownClass()

    @classmethod
    def _new_opener(cls):
        jar = http.cookiejar.CookieJar()
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar

    @classmethod
    def _healthy(cls, base_url):
        try:
            with urllib.request.urlopen(base_url + "/api/health", timeout=0.5) as response:
                return response.status == 200
        except Exception:
            return False

    @classmethod
    def _terminate(cls, process):
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    @classmethod
    def _read_log(cls):
        try:
            with open(cls.log_path, "r", encoding="utf-8", errors="replace") as handle:
                return handle.read()
        except OSError:
            return ""

    # -- HTTP 辅助 ------------------------------------------------------
    def request(self, path, payload=None, opener=None, method=None):
        opener = opener or self.opener
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method or ("POST" if payload is not None else "GET"),
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with opener.open(request, timeout=20) as response:
                return response.status, dict(response.headers), response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, dict(exc.headers), exc.read().decode("utf-8")

    def get_json(self, path, expected_status=200):
        status, headers, raw = self.request(path)
        self.assertEqual(status, expected_status, f"GET {path} 返回 {status}：{raw[:500]}")
        self.assertIn("application/json", headers.get("Content-Type", ""))
        return json.loads(raw), raw

    def post_json(self, path, payload, expected_status=200):
        status, headers, raw = self.request(path, payload)
        self.assertEqual(status, expected_status, f"POST {path} 返回 {status}：{raw[:500]}")
        self.assertIn("application/json", headers.get("Content-Type", ""))
        return json.loads(raw), raw

    def start_round(self, set_id="trend_cross"):
        data, raw = self.post_json("/api/round", {"set_id": set_id})
        return data, raw

    def debug_round(self, set_id, target_key, order):
        data, _ = self.post_json(
            "/api/_debug/round", {"set_id": set_id, "target_key": target_key, "order": list(order)}
        )
        session_payload, _ = self.get_json("/api/_debug/session")
        session = session_payload["session"]
        self.assertEqual(session["set_id"], set_id)
        self.assertEqual(session["target_key"], target_key)
        self.assertEqual(session["order"], list(order))
        return data, session

    def analyze(self, text, mode="local", **extra):
        payload = {"text": text, "mode": mode}
        payload.update(extra)
        return self.post_json("/api/analyze", payload)

    def reveal(self):
        return self.post_json("/api/reveal", {})


class HealthAndRoundTest(ServerProcessTest):
    def test_health_endpoint_shape_and_no_leak(self):
        data, raw = self.get_json("/api/health")
        self.assertTrue(data["ok"])
        self.assertEqual(data["app"], "背对背讲图 Demo")
        self.assertTrue(data["debug"])
        self.assertIn("sets", data)
        self.assertEqual({entry["id"] for entry in data["sets"]}, {"trend_cross", "peak_order", "delta_size"})
        model = data["model"]
        self.assertTrue(model["configured"], "ZJ_MODEL_FAKE=1 时 configured 应为 true")
        self.assertEqual(model["mode"], "fake")
        self.assertEqual(model["model"], "fake-model")
        assert_no_identity_leak(self, raw, "/api/health")

    def test_round_hides_target_identity_but_ships_speaker_series(self):
        for set_id in ("trend_cross", "peak_order", "delta_size"):
            with self.subTest(set=set_id):
                data, raw = self.start_round(set_id)
                assert_no_identity_leak(self, raw, f"/api/round?set_id={set_id}")
                self.assertEqual(data["set_id"], set_id)
                self.assertFalse(data["demo"])
                self.assertEqual(data["followup_left"], 1)
                self.assertEqual(data["analysis_count"], 0)
                self.assertTrue(data["session_created"])

                # 修订契约：speaker_target 只有 series（A/B 数列），不含槽位/标签/内部 key。
                self.assertEqual(set(data["speaker_target"]), {"series"})
                speaker_series = data["speaker_target"]["series"]
                self.assertEqual(set(speaker_series), {"A", "B"})

                set_obj = engine.get_set(set_id)
                chart_series_dumps = [
                    json.dumps(chart["series"], sort_keys=True) for chart in set_obj["charts"]
                ]
                # 讲者目标数列必须恰好是其中一张图（只有数列，无法判断是哪张候选槽位）
                self.assertIn(json.dumps(speaker_series, sort_keys=True), chart_series_dumps)
                self.assertEqual(len(set(chart_series_dumps)), 2)

                # 两张候选：甲/乙槽位 + 各自数列，集合等于本套两张图。
                self.assertEqual([cand["slot"] for cand in data["candidates"]], ["甲", "乙"])
                for cand in data["candidates"]:
                    self.assertEqual(set(cand), {"slot", "series"})
                    self.assertEqual(set(cand["series"]), {"A", "B"})
                self.assertEqual(
                    sorted(json.dumps(cand["series"], sort_keys=True) for cand in data["candidates"]),
                    sorted(chart_series_dumps),
                )
                self.assertTrue(any(cookie.name == "zj_sid" for cookie in self.jar))
                self.assertTrue(data["manual_catalog"])
                self.assertEqual(len(data["manual_quick"]), 4)
                self.assertTrue(data["modes"]["local"])
                self.assertTrue(data["modes"]["manual"])
                self.assertTrue(data["modes"]["online"])
                self.assertEqual(data["default_mode"], "online")


class AnalyzeTrajectoryTest(ServerProcessTest):
    BASE = "两组每周都比上周多做了题。"

    def test_ambiguous_then_unique_then_zero(self):
        self.debug_round("trend_cross", "A", ["B", "A"])  # 甲=早反超，乙=晚反超（目标晚反超）

        first, raw_first = self.analyze(self.BASE)
        self.assertEqual(first["status"], "ambiguous")
        self.assertEqual(set(first["remaining"]), {"甲", "乙"})
        self.assertEqual(first["mode_used"], "local")
        self.assertEqual(first["mode_label"], "本地规则（离线兜底）")
        self.assertIsNone(first["fallback"])
        self.assertEqual(first["followup_left"], 1)
        self.assertEqual(first["analysis_count"], 1)
        ask = first["ask"]
        self.assertIsNotNone(ask, "多解时应给出追问")
        self.assertEqual(ask["followup_left"], 1)
        self.assertEqual(len(ask["options"]), 2)
        self.assertIn("第几周", ask["question"])
        assert_no_identity_leak(self, raw_first, "/api/analyze(ambiguous)")

        option = next((opt for opt in ask["options"] if "第 4 周" in opt["label"]), None)
        self.assertIsNotNone(option, f"追问选项应包含第 4 周：{ask['options']}")
        sentence = option["sentence"]
        self.assertTrue(sentence.endswith("。"))
        second, raw_second = self.analyze(self.BASE + " " + sentence, followup=True)
        self.assertEqual(second["status"], "unique")
        self.assertEqual(second["remaining"], ["乙"])
        self.assertTrue(second["is_followup"])
        self.assertEqual(second["added_text"], sentence)
        self.assertEqual(second["followup_left"], 0)
        self.assertIsNone(second["ask"], "追问机会用完后不应再显示追问")
        self.assertEqual(second["analysis_count"], 2)
        # 契约修订（12/2）：analyze 的 candidates 也带 series，供前端画候选卡；
        # 它不参与 remaining 判定，这里只校验形状。
        for candidate in second["candidates"]:
            self.assertEqual(set(candidate["series"]), {"A", "B"})
            for group in ("A", "B"):
                self.assertEqual(len(candidate["series"][group]), 5)
        unique_candidate = next(c for c in second["candidates"] if c["slot"] == "乙")
        self.assertTrue(unique_candidate["holds"])
        self.assertTrue(unique_candidate["supports"])
        self.assertEqual(unique_candidate["excludes"], [])
        first_lead_support = next(
            support for support in unique_candidate["supports"] if "首次超过" in support["text"]
        )
        self.assertIn(4, first_lead_support["weeks"])
        self.assertIn("10", first_lead_support["readings"])
        self.assertIn("9", first_lead_support["readings"])
        assert_no_identity_leak(self, raw_second, "/api/analyze(unique)")

        changed = self.BASE + " A 从第 1 周起就一直领先。"
        third, raw_third = self.analyze(changed)
        self.assertEqual(third["status"], "zero")
        self.assertEqual(third["remaining"], [])
        self.assertIsNotNone(third["zero_reason"])
        self.assertFalse(third["is_followup"])
        self.assertEqual(third["analysis_count"], 3)
        self.assertTrue(third["suggestions"])
        for cand in third["candidates"]:
            self.assertFalse(cand["holds"])
            self.assertTrue(cand["excludes"])
            self.assertTrue(all(not check["holds"] for check in cand["excludes"]))
        assert_no_identity_leak(self, raw_third, "/api/analyze(zero)")


class RevealTest(ServerProcessTest):
    BASE = "两组每周都比上周多做了题。"
    DISTINGUISH = BASE + " A 到第 4 周才第一次超过 B。"
    CONTRADICT = BASE + " A 从第 1 周起就一直领先。"

    def _reveal_after(self, target_key, order, texts):
        data, session = self.debug_round("trend_cross", target_key, order)
        for text in texts:
            result, _ = self.analyze(text)
            self.assertIn(result["status"], ("ambiguous", "unique", "zero"))
        payload, _ = self.reveal()
        return payload, session

    def test_four_outcomes(self):
        set_obj = engine.get_set("trend_cross")
        chart_a = engine.chart_by_key(set_obj, "A")  # 晚反超
        chart_b = engine.chart_by_key(set_obj, "B")  # 早反超

        scenarios = [
            # (outcome, target_key, texts)
            ("ambiguous", "B", [self.BASE]),
            ("unique_target", "A", [self.DISTINGUISH]),
            ("wrong_target", "B", [self.DISTINGUISH]),
            ("zero", "A", [self.CONTRADICT]),
        ]
        payloads = {}
        for outcome, target_key, texts in scenarios:
            with self.subTest(outcome=outcome):
                payload, _session = self._reveal_after(target_key, ["A", "B"], texts)
                payloads[outcome] = payload
                self.assertEqual(payload["outcome"], outcome)
                self.assertTrue(payload["outcome_label"].strip())
                self.assertEqual(len(payload["history"]), payload["analysis_count"])
                self.assertEqual(payload["target_slot"], "乙" if target_key == "B" else "甲")
                self.assertIn(payload["target_label"], REVEAL_LABELS)
                for index, item in enumerate(payload["history"], start=1):
                    self.assertEqual(item["n"], index)
                    self.assertIn(item["status"], ("ambiguous", "unique", "zero"))

        self.assertEqual(payloads["ambiguous"]["target_label"], "早反超")
        self.assertEqual(set(payloads["ambiguous"]["matched"]), {"甲", "乙"})
        self.assertEqual(set(payloads["ambiguous"]["first_remaining"]), {"甲", "乙"})
        self.assertEqual(set(payloads["ambiguous"]["latest_remaining"]), {"甲", "乙"})
        self.assertEqual(payloads["ambiguous"]["analysis_count"], 1)
        self.assertEqual(payloads["ambiguous"]["target_series"], chart_b["series"])

        self.assertEqual(payloads["unique_target"]["target_label"], "晚反超")
        self.assertEqual(payloads["unique_target"]["matched"], ["甲"])
        self.assertEqual(payloads["unique_target"]["latest_remaining"], ["甲"])
        self.assertEqual(payloads["unique_target"]["target_series"], chart_a["series"])

        self.assertEqual(payloads["wrong_target"]["target_label"], "早反超")
        self.assertEqual(payloads["wrong_target"]["matched"], ["甲"])
        self.assertNotIn("乙", payloads["wrong_target"]["matched"])

        self.assertEqual(payloads["zero"]["matched"], [])
        self.assertEqual(payloads["zero"]["latest_remaining"], [])
        self.assertEqual(payloads["zero"]["target_label"], "晚反超")

    def test_reveal_requires_analysis(self):
        self.debug_round("trend_cross", "A", ["A", "B"])
        status, _, raw = self.request("/api/reveal", {})
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw)["code"], "no_analysis")


class ErrorHandlingTest(ServerProcessTest):
    def test_followup_can_only_be_used_once(self):
        self.start_round("trend_cross")
        first, _ = self.analyze("两组每周都比上周多做了题。", followup=True)
        self.assertTrue(first["is_followup"])
        self.assertEqual(first["followup_left"], 0)
        self.assertIsNone(first["ask"])
        status, _, raw = self.request("/api/analyze", {"text": "两组每周都比上周多做了题。", "followup": True})
        self.assertEqual(status, 429)
        self.assertEqual(json.loads(raw)["code"], "followup_used")

    def test_empty_text_returns_400(self):
        self.start_round("trend_cross")
        for text in ("", "   ", "\n\t"):
            with self.subTest(text=repr(text)):
                status, _, raw = self.request("/api/analyze", {"text": text})
                self.assertEqual(status, 400)
                self.assertEqual(json.loads(raw)["code"], "empty_text")

    def test_manual_mode_requires_non_empty_text(self):
        self.start_round("trend_cross")
        status, _, raw = self.request(
            "/api/analyze",
            {"text": "", "mode": "manual", "manual_facts": [{"type": "always_lead", "params": {"group": "A"}}]},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(raw)["code"], "empty_text")

    def test_no_session_returns_409(self):
        fresh_opener, _fresh_jar = self._new_opener()
        status, _, raw = self.request("/api/analyze", {"text": "两组"}, opener=fresh_opener)
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw)["code"], "no_round")

        status, _, raw = self.request("/api/reveal", {}, opener=fresh_opener)
        self.assertEqual(status, 409)
        self.assertEqual(json.loads(raw)["code"], "no_round")

        status, _, raw = self.request("/api/_debug/session", opener=fresh_opener)
        self.assertEqual(status, 409)


class DemoTest(ServerProcessTest):
    def test_demo_round_is_fixed_and_hides_labels(self):
        data, raw = self.post_json("/api/demo/round", {})
        assert_no_identity_leak(self, raw, "/api/demo/round")
        self.assertTrue(data["demo"])
        self.assertEqual(data["set_id"], "trend_cross")
        self.assertEqual(set(data["speaker_target"]), {"series"})
        set_obj = engine.get_set("trend_cross")
        chart_a = engine.chart_by_key(set_obj, "A")  # 晚反超 = 演示固定目标
        self.assertEqual(data["speaker_target"]["series"], chart_a["series"])
        session_payload, _ = self.get_json("/api/_debug/session")
        session = session_payload["session"]
        self.assertTrue(session["demo"])
        self.assertEqual(session["target_key"], "A")
        self.assertEqual(session["order"], ["B", "A"])

    def test_demo_steps_exist_and_produce_expected_statuses(self):
        demo, raw = self.get_json("/api/demo")
        self.assertEqual(demo["set_id"], "trend_cross")
        self.assertTrue(demo["target_fixed"])
        self.assertTrue(demo["note"].strip())
        steps = demo["steps"]
        self.assertEqual([step["id"] for step in steps], ["ambiguous", "distinguish", "contradict"])
        for step in steps:
            self.assertTrue(step["title"].strip())
            self.assertTrue(step["text"].strip())
            self.assertTrue(step["expect"].strip())

        expected_status = {"ambiguous": "ambiguous", "distinguish": "unique", "contradict": "zero"}
        for step in steps:
            with self.subTest(step=step["id"]):
                self.post_json("/api/demo/round", {})  # 每步从固定目标的新一局开始
                result, raw_analyze = self.post_json("/api/analyze", {"text": step["text"]})
                self.assertEqual(result["status"], expected_status[step["id"]])
                self.assertEqual(result["mode_used"], "online", "fake 模式下 auto 应走 online 测试替身")
                self.assertEqual(result["mode_label"], "在线模型")
                self.assertIsNone(result["fallback"])
                assert_no_identity_leak(self, raw_analyze, f"/api/analyze(demo:{step['id']})")
                if step["id"] == "ambiguous":
                    self.assertEqual(set(result["remaining"]), {"甲", "乙"})
                    self.assertIsNotNone(result["ask"])
                elif step["id"] == "distinguish":
                    self.assertEqual(result["remaining"], ["乙"])
                    self.assertIsNone(result["ask"])
                    payload, _ = self.reveal()
                    self.assertEqual(payload["outcome"], "unique_target")
                    self.assertEqual(payload["target_label"], "晚反超")
                else:
                    self.assertEqual(result["remaining"], [])
                    self.assertIsNotNone(result["zero_reason"])


class ManualModeTest(ServerProcessTest):
    def test_manual_facts_filter_unique(self):
        self.debug_round("trend_cross", "A", ["A", "B"])
        payload = {
            "text": "这是我手动确认的关系。",
            "mode": "manual",
            "manual_facts": [{"type": "first_lead_week", "params": {"group": "A", "week": 4}}],
        }
        result, raw = self.post_json("/api/analyze", payload)
        self.assertEqual(result["status"], "unique")
        self.assertEqual(result["remaining"], ["甲"])
        self.assertEqual(result["mode_used"], "manual")
        self.assertEqual(result["mode_label"], "手动选关系")
        self.assertIsNone(result["fallback"])
        self.assertEqual(result["facts"][0]["type"], "first_lead_week")
        self.assertEqual(result["unsupported"], [])
        assert_no_identity_leak(self, raw, "/api/analyze(manual unique)")

    def test_manual_facts_filter_zero(self):
        self.debug_round("trend_cross", "A", ["A", "B"])
        result, _ = self.post_json(
            "/api/analyze",
            {
                "text": "手动确认：A 一直领先",
                "mode": "manual",
                "manual_facts": [{"type": "always_lead", "params": {"group": "A"}}],
            },
        )
        self.assertEqual(result["status"], "zero")
        self.assertEqual(result["remaining"], [])
        self.assertIsNotNone(result["zero_reason"])
        self.assertTrue(result["zero_reason"]["facts"])
        for conflict in result["zero_reason"]["facts"]:
            self.assertEqual(len(conflict["per_candidate"]), 2)
            for evidence in conflict["per_candidate"]:
                self.assertTrue(evidence["fail_why"])

    def test_invalid_manual_facts_leave_both_candidates(self):
        self.debug_round("trend_cross", "A", ["A", "B"])
        result, _ = self.post_json(
            "/api/analyze",
            {
                "text": "手动确认一条不支持的关系",
                "mode": "manual",
                "manual_facts": [{"type": "future_relation", "params": {}}],
            },
        )
        self.assertEqual(result["status"], "unparsed")
        self.assertEqual(set(result["remaining"]), {"甲", "乙"})
        self.assertTrue(result["unsupported"])
        for cand in result["candidates"]:
            self.assertIsNone(cand["holds"])


class IsolationTest(ServerProcessTest):
    """隔离验收：四次模型请求正文逐字相同，且不含目标/顺序/数列。"""

    TEXT = "A 到第 4 周才第一次超过 B。"

    def test_four_runs_send_identical_model_requests(self):
        records = []
        for target_key in ("A", "B"):
            for order in (["A", "B"], ["B", "A"]):
                with self.subTest(target=target_key, order=order):
                    self.post_json("/api/_debug/reset_llm_log", {})
                    self.post_json(
                        "/api/_debug/round",
                        {"set_id": "trend_cross", "target_key": target_key, "order": list(order)},
                    )
                    result, raw_analyze = self.post_json(
                        "/api/analyze", {"text": self.TEXT, "mode": "online"}
                    )
                    self.assertEqual(result["mode_used"], "online")
                    self.assertEqual(result["status"], "unique")
                    llm, _ = self.get_json("/api/_debug/last_llm_request")
                    session_payload, _ = self.get_json("/api/_debug/session")
                    session = session_payload["session"]
                    self.assertEqual(session["target_key"], target_key)
                    self.assertEqual(session["order"], list(order))
                    self.assertIsNotNone(llm["request"])
                    self.assertEqual(len(llm["log"]), 1, "reset 后应只剩本次请求记录")
                    records.append(
                        {
                            "target_key": target_key,
                            "order": list(order),
                            "request": llm["request"],
                            "remaining": result["remaining"],
                            "session": session,
                            "raw_analyze": raw_analyze,
                        }
                    )

        # 1) 四次 request.body 的 JSON 序列化逐字相同（键序与规范化两种都验）。
        canonical_bodies = {
            json.dumps(record["request"]["body"], ensure_ascii=False, sort_keys=True)
            for record in records
        }
        self.assertEqual(len(canonical_bodies), 1, f"四次请求正文不一致：{canonical_bodies}")
        insertion_bodies = {
            json.dumps(record["request"]["body"], ensure_ascii=False) for record in records
        }
        self.assertEqual(len(insertion_bodies), 1, "四次请求正文按原键序也必须逐字相同")
        body_text = next(iter(canonical_bodies))

        # 2) 请求 URL / 正文只含固定抽取说明 + 讲稿。
        for record in records:
            self.assertEqual(record["request"]["url"], "http://fake.local/v1/chat/completions")
        body = records[0]["request"]["body"]
        self.assertEqual(set(body), {"model", "messages", "temperature", "max_tokens", "stream"})
        self.assertEqual(body["model"], "fake-model")
        self.assertEqual(body["temperature"], 0)
        self.assertFalse(body["stream"])
        self.assertEqual([message["role"] for message in body["messages"]], ["system", "user"])
        self.assertEqual(body["messages"][1]["content"], "讲者原话：" + self.TEXT)
        self.assertNotIn("api_key", body_text.lower())

        # 3) 正文不含目标/顺序/图表数列/揭晓标签。
        for label in REVEAL_LABELS:
            self.assertNotIn(label, body_text, f"模型请求正文出现揭晓标签 {label}")
        self.assertNotIn("target", body_text.lower())
        self.assertNotIn("目标", body_text)
        self.assertNotIn('"order"', body_text)
        self.assertNotIn('"slot"', body_text)
        self.assertNotIn('"speaker_target"', body_text)
        self.assertNotIn('"candidates"', body_text)
        for slot in SLOTS:
            self.assertNotIn(slot, body_text)
        for set_obj in engine.load_data()["sets"]:
            for chart in set_obj["charts"]:
                for group in ("A", "B"):
                    for serialized in series_serializations(chart["series"][group]):
                        self.assertNotIn(
                            serialized,
                            body_text,
                            f"{set_obj['id']}/{chart['key']}/{group} 的数列 {serialized!r} 泄漏进模型请求",
                        )

        # 4) 四次分析结果 remaining 用会话 order 映射回图 key 后一致。
        mapped = []
        for record in records:
            order = record["session"]["order"]
            keys = tuple(sorted(order[SLOTS.index(slot)] for slot in record["remaining"]))
            mapped.append(keys)
            self.assertEqual(len(record["remaining"]), 1)
        self.assertEqual(set(mapped), {("A",)}, f"四次剩余候选映射回图 key 不一致：{mapped}")
        for record in records:
            assert_no_identity_leak(self, record["raw_analyze"], "/api/analyze(isolation)")


class StaticPageTest(ServerProcessTest):
    def test_index_returns_html(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertTrue(body.strip(), "首页不能是空响应")


if __name__ == "__main__":
    unittest.main(verbosity=2)
