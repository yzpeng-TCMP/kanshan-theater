# -*- coding: utf-8 -*-
"""端到端验收：真实浏览器里走一遍主路径、迁移测试和移动端布局。"""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
errors = []
results = []


def check(name, condition, detail=""):
    results.append((name, bool(condition), detail))
    print(("PASS " if condition else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))


def wait_text(page, selector, text, timeout=8000):
    page.wait_for_function(
        """([sel, txt]) => {
            const nodes = Array.from(document.querySelectorAll(sel));
            return nodes.some(n => (n.textContent || '').includes(txt));
        }""",
        arg=[selector, text],
        timeout=timeout,
    )


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
    page.on("pageerror", lambda exc: errors.append("pageerror: " + str(exc)))
    page.on("console", lambda msg: errors.append("console: " + msg.text) if msg.type == "error" else None)

    page.goto(BASE + "/", wait_until="networkidle")
    check("首页标题", page.title().startswith("这两个数能比吗"), page.title())
    check("示例草稿加载", "30.97" in page.inner_text("#sampleDraftText"))
    check("侧栏两份材料", page.locator(".mini-source").count() == 2, page.locator(".mini-source").count())
    check("规则模式标注", "规则核对模式" in page.inner_text("#modeBadge"))

    # 1. 草稿核对
    page.click("#checkDraftBtn")
    page.wait_for_selector(".draft-result", timeout=8000)
    page.wait_for_timeout(300)
    check("草稿标注数量", page.locator(".draft-result .annotation").count() == 5,
          page.locator(".draft-result .annotation").count())
    check("草稿必改计数", "2 处必须修改" in page.inner_text(".draft-result .draft-summary"))
    check("草稿改写版本", page.locator(".draft-result .corrected-box").count() == 1)
    check("草稿可保留数字", page.locator(".draft-result .supported-chip").count() >= 3)
    check("草稿后草稿栏仍展开", "collapsed" not in (page.get_attribute(".draft-banner", "class") or ""))

    # 2. 干净草稿
    page.click("#toggleCleanDraftBtn")
    page.click("#checkDraftBtn")
    page.wait_for_function("document.querySelectorAll('.draft-result').length >= 2", timeout=8000)
    page.wait_for_timeout(300)
    last = page.locator(".draft-result").last
    check("干净草稿无必改", last.locator(".annotation.error").count() == 0,
          last.locator(".annotation").count())
    check("干净草稿可保留数字", last.locator(".supported-chip").count() >= 3)

    # 3. 一次澄清 -> 全市答案
    page.fill("#askInput", "深圳地铁 2024 年客流")
    page.press("#askInput", "Enter")
    page.wait_for_selector(".turn-card.clarify", timeout=8000)
    page.locator(".turn-card.clarify .option-btn").first.click()
    wait_text(page, ".sentence-block", "30.97")
    check("澄清后得到全市数", "30.97" in page.inner_text(".sentence-block"))
    check("全市句含主语", "深圳全市轨道交通" in page.inner_text(".sentence-block"))
    check("字段面板同步", "深圳全市轨道交通" in page.inner_text("#fieldList"))
    check("首次追问后草稿栏收起", "collapsed" in (page.get_attribute(".draft-banner", "class") or ""))

    # 4. 换主语
    page.click('[data-scope="operator"]')
    wait_text(page, ".sentence-block", "28.54")
    check("换主语后 28.54", "28.54" in page.locator(".sentence-block").last.inner_text())
    check("运营方句注明不含范围", "不含港铁运营线路和有轨电车" in page.locator(".sentence-block").last.inner_text())

    # 5. 人数澄清 -> 资料不足
    page.fill("#askInput", "2024 年深圳地铁有多少人坐过？")
    page.press("#askInput", "Enter")
    page.wait_for_selector(".turn-card.clarify", timeout=8000)
    option = page.locator(".turn-card.clarify .option-btn", has_text="不同乘客人数")
    option.first.click()
    page.wait_for_selector(".turn-card.insufficient", timeout=8000)
    check("去重人数资料不足", "按人去重" in page.inner_text(".turn-card.insufficient"))
    check("缺项写清要补什么", "按乘客去重" in page.inner_text(".turn-card.insufficient"))

    # 5b. 澄清链：人数 → 总客运量 → 全市，应直接到达答案，不等新澄清
    clarify_before = page.locator(".turn-card.clarify").count()
    page.fill("#askInput", "2024 年深圳地铁有多少人坐过？")
    page.press("#askInput", "Enter")
    page.wait_for_function(
        "() => document.querySelectorAll('.turn-card.clarify').length > %d" % clarify_before,
        timeout=8000,
    )
    people_clarify_count = page.locator(".turn-card.clarify").count()
    page.locator(".turn-card.clarify").last.locator(".option-btn", has_text="总客运量").first.click()
    page.wait_for_function(
        "() => document.querySelectorAll('.turn-card.clarify').length > %d" % people_clarify_count,
        timeout=8000,
    )
    page.wait_for_timeout(200)
    page.locator(".turn-card.clarify").last.locator(".option-btn").first.click()
    page.wait_for_function(
        "() => Array.from(document.querySelectorAll('.sentence-block')).some(n => n.textContent.includes('30.97'))",
        timeout=8000,
    )
    page.wait_for_timeout(300)
    clarify_after = page.locator(".turn-card.clarify").count()
    check("澄清链直接到达答案", "30.97" in page.locator(".sentence-block").last.inner_text())
    check("澄清链只多一次范围追问", clarify_after == people_clarify_count + 1, (people_clarify_count, clarify_after))

    # 6. 比较
    page.fill("#askInput", "这两个数能比吗？")
    page.press("#askInput", "Enter")
    page.wait_for_selector(".turn-card.compare", timeout=8000)
    check("比较表四行", page.locator(".compare-table tbody tr").count() == 4,
          page.locator(".compare-table tbody tr").count())
    check("范围不同被标出", page.locator(".status-pill.diff").count() >= 1)
    check("差额标注计算值", "计算值" in page.inner_text(".turn-card.compare"))

    # 7. 年份不足
    page.fill("#askInput", "2025 年深圳地铁客运量是多少？")
    page.press("#askInput", "Enter")
    page.wait_for_selector(".turn-card.insufficient", timeout=8000)
    page.wait_for_timeout(300)
    check("2025 保留年份", "2025" in page.inner_text("#fieldList"))
    insufficient = page.locator(".turn-card.insufficient").last
    check("2025 不拿旧数顶替", "没有用 2024 年的数字顶替" in insufficient.inner_text())
    check("2025 无 30.97", "30.97" not in insufficient.inner_text())

    # 8. 迁移测试
    page.click('.tab[data-tab="transfer"]')
    page.wait_for_selector("#campusQuestions .question-card", timeout=5000)
    check("迁移题面三道", page.locator("#campusQuestions .question-card").count() == 3)
    page.click("#transferDemoBtn")
    page.wait_for_selector(".question-feedback.ok", timeout=8000)
    check("迁移演示 3/3", "3/3" in page.inner_text("#campusResult"))
    check("迁移反馈三条", page.locator(".question-feedback.ok").count() == 3,
          page.locator(".question-feedback.ok").count())
    page.screenshot(path="/tmp/e2e_transfer.png", full_page=True)

    # 9. 方法页
    page.click('.tab[data-tab="method"]')
    page.wait_for_selector("#methodSources .source-card", timeout=5000)
    check("方法页材料卡三张", page.locator("#methodSources .source-card").count() == 3)
    check("方法页知乎入口", page.locator("#zhihuLink a").count() == 1)
    page.screenshot(path="/tmp/e2e_method.png", full_page=True)

    # 10. 桌面首页大图
    page.click('.tab[data-tab="desk"]')
    page.reload(wait_until="networkidle")
    page.screenshot(path="/tmp/e2e_home.png", full_page=False)

    # 11. 移动端布局与溢出
    mobile = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    mobile.goto(BASE + "/", wait_until="networkidle")
    metrics = mobile.evaluate("({sw: document.documentElement.scrollWidth, iw: window.innerWidth, body: document.body.scrollWidth})")
    check("移动端无横向溢出", metrics["sw"] <= metrics["iw"] + 1, metrics)
    mobile.screenshot(path="/tmp/e2e_mobile_home.png", full_page=False)
    mobile.fill("#askInput", "2024 年深圳全市轨道交通客运量是多少？")
    mobile.press("#askInput", "Enter")
    mobile.wait_for_selector(".turn-card .sentence-block", timeout=8000)
    mobile.screenshot(path="/tmp/e2e_mobile_answer.png", full_page=False)
    metrics2 = mobile.evaluate("({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
    check("移动端答案页无横向溢出", metrics2["sw"] <= metrics2["iw"] + 1, metrics2)

    # 12. 直达链接
    page.goto(BASE + "/?q=" + "%E8%BF%99%E4%B8%A4%E4%B8%AA%E6%95%B0%E8%83%BD%E6%AF%94%E5%90%97", wait_until="networkidle")
    page.wait_for_selector(".turn-card.compare, .turn-card.clarify, .turn-card.insufficient, .turn-card.answer", timeout=8000)
    check("?q= 直达问法", page.locator(".msg-user").count() >= 1)

    browser.close()

print("\n控制台错误:", errors if errors else "无")
failed = [r for r in results if not r[1]]
print("结果: %d/%d 通过" % (len(results) - len(failed), len(results)))
sys.exit(1 if failed else 0)
