# 背对背讲图 Demo · 实现契约（前端 / 验收共用）

更新于 2026-12-02。本文只列**事实与接口**，不含过程记录。产品背景与决策见
[`../CONTEXT_COLD.md`](../../CONTEXT_COLD.md)（冷数据，按需检索）。

## 0. 目录与职责

```
project_J_背对背讲图/
  demo/
    app.py            服务端（标准库，零依赖）        ← 已实现
    engine.py         关系抽取 / 筛选 / 证据引擎       ← 已实现
    model_client.py   在线模型客户端 + 请求记录         ← 已实现
    data/charts.json  3 套自制双折线题（每套 2 张）    ← 已实现
    web/              单页前端（index.html/app.js/style.css）← 前端任务
    tests/            独立验收测试（stdlib unittest）  ← 验收任务
    eval/             模型 6 用例 + 隔离报告           ← 验收任务
    docs/CONTRACT.md  本文件
  ../../CONTEXT_HOT.md / CONTEXT_COLD.md               根目录冷热分离交接
```

前端不得改动 `app.py`、`engine.py`、`model_client.py`、`data/`；验收任务不得改动
`web/`。若接口与本文不符，先在回报里说明，不要自行改服务端。

## 1. 启动

```bash
cd project_J_背对背讲图/demo
python3 app.py --port 8787 --debug     # 本机 http://127.0.0.1:8787
```

- 在线模型需要环境变量：`ZJ_MODEL_BASE_URL`、`ZJ_MODEL_NAME`、`ZJ_MODEL_API_KEY`；
  未配置时页面必须显示「本地规则（离线兜底）」。
- `--debug` 才开放 `/api/_debug/*`（隔离验收用）。
- 前端是纯静态三件套，无构建步骤、无 CDN、无外链字体；图表用内联 SVG 画。

## 2. 产品交互（必须实现）

**核心隐喻：屏幕左右"背对背"。** 左边讲者看得到目标图，右边搭档只看得到讲者写的文字。
候选顺序与揭晓标签只在服务端会话里；讲者侧目标数列（`speaker_target.series`）会下发页面用于左栏渲染，但搭档面板在揭晓前不显示目标身份，送往模型的请求只含讲稿。

1. **开局**：进入即 `POST /api/round`（或由用户选第 1/2/3 套题）。左栏显示目标图
   （SVG，含图例 A 组实线/圆点、B 组虚线/方点）。右栏是空状态：
   「搭档在另一侧，只听到你的文字，看不到这张图。」
2. **讲稿**：左栏 textarea + 按钮「交给搭档」（快捷键 Cmd/Ctrl+Enter）。
   提交后右栏显示：
   - 「我听到的是」：每条 fact 一张 chip，显示标准复述 + 引用的原话片段；
   - 状态条：`ambiguous` 还留下 2 张 / `unique` 只剩 1 张 / `zero` 零匹配 / `unparsed` 无法判断；
   - 候选图卡（甲/乙，SVG）逐张展示：仍成立→高亮证据周次；被排除→灰显并说明
     「被哪句话排除」；`unparsed` 时两张都标「待判断」。
   - 证据落周次：每个候选卡下列出「支持它的关系」或「排除它的关系」，含周次与读数。
3. **追问（每局一次）**：`ask` 非空时右栏显示搭档的追问 + 可直接点的标准句选项 +
   自由输入框。点击选项/提交回答时，把标准句追加到原讲稿后（空格分隔），
   以 `followup:true` 调 `/api/analyze`；`followup_left` 归零后不再显示追问。
4. **改稿**：讲者可直接改 textarea，再点「改稿重算」（`followup:false`），不限次数；
   每次结果都更新右栏，形成「多解 → 唯一 → 零匹配」的可复跑轨迹。
5. **揭晓**：右栏「揭晓目标」按钮（至少分析过一次才可用）→ `POST /api/reveal`，
   显示目标槽位与揭晓标签（如「晚反超」）、判定文案（锁定成功/仍有多解/误排除/零匹配）、
   目标图、以及每一步的历史（第 n 句补了什么、还剩哪几张）。
6. **重开**：清空讲稿、追问、筛选和揭晓，重新随机目标与候选顺序（同套题或换套题）。
7. **模式徽标**：页面顶部始终显示当前抽取来源：`在线模型` / `本地规则（离线兜底）` /
   `手动选关系`；若发生兜底，显示黄色提示（`fallback` 文案）。每次分析结果里
   `mode_used` 是准的，徽标以最近一次分析结果为准，未分析时看 `/api/health`。
8. **手动模式**：顶部可切「手动选关系」。不依赖模型，展示 `manual_quick` 快捷断言 +
   `manual_catalog` 分组勾选（来自 round 响应）。选好后「用这些关系筛图」→
   `POST /api/analyze {mode:"manual", manual_facts:[{type,params},...]}`。
   切回自动模式即可继续正常讲稿。
9. **90 秒演示条**：页面底部或顶部，可折叠。按钮「开始演示」调
   `POST /api/demo/round`（固定目标，保证可重复；页面上注明"演示脚本固定目标，
   正常模式随机"）；再提供 `GET /api/demo` 的三个步骤按钮，点击即填入对应讲稿并自动
   分析：`ambiguous → distinguish → contradict`。旁边写清预期效果。
10. **手机**：390px 宽时左右两栏上下堆叠，图不横向溢出，按钮可点；顶部模式徽标可见。
11. **页脚**：数据说明（团队自制练习数据，未使用真实班级成绩）、隔离说明
    （揭晓前不显示目标身份；在线模型只收到讲稿 + 固定抽取说明）、纸质版材料链接文字。

## 3. 接口

所有响应 `Content-Type: application/json; charset=utf-8`。错误响应
`{"error": "...", "code": "..."}`，HTTP 4xx/5xx。

### GET /api/health

```json
{"ok":true,"app":"背对背讲图 Demo","version":"0.1.0","debug":true,
 "model":{"configured":false,"mode":"offline","model":null,"timeout":12.0},
 "sets":[{"id":"trend_cross","index":1,"family":"crossing"}, "..."]}
```
`model.configured` 为 false 时页面默认徽标 = 本地规则。

### POST /api/round（新开/重开一局，响应设置 zj_sid Cookie）

请求可选：`{"set_id":"trend_cross"}`；不带 `set_id` 则随机一套。
（`POST /api/reset` 与 `/api/round` 等价。）

响应（**不含目标槽位/标签/内部 key；含讲者侧渲染用的 `speaker_target.series`**）：

```json
{"set_id":"trend_cross","set_index":1,"title":"每周完成练习数（道）","unit":"道",
 "speaker_target":{"series":{"A":[2,4,7,10,13],"B":[4,5,8,9,11]}},
 "weeks":["第 1 周","第 2 周","第 3 周","第 4 周","第 5 周"],"y_max":14,
 "family":"crossing",
 "candidates":[
   {"slot":"甲","series":{"A":[2,4,7,10,13],"B":[4,5,8,9,11]}},
   {"slot":"乙","series":{"A":[2,4,7,10,13],"B":[4,5,6,9,11]}}],
 "followup_left":1,"analysis_count":0,"demo":false,
 "manual_catalog":[{"title":"整体与每周趋势","options":[
    {"id":"...","label":"两组整体在上升","fact":{"type":"trend","params":{"groups":"both","direction":"up"}}}]}],
 "manual_quick":[{"id":"...","label":"...","fact":{...}}],
 "modes":{"online":false,"local":true,"manual":true},
 "default_mode":"local","session_created":true}
```

- 候选顺序是随机/固定的「甲、乙」展示位置；`series` 的键 A/B 是图例组名。
- `speaker_target.series` **只给讲者左栏画目标图**，不含槽位/标签/内部 key；
  单人练习时浏览器必然持有目标数列，隔离边界是「模型请求只含讲稿」以及
  「搭档面板在揭晓前不显示目标身份」。前端不得据此在搭档面板标记哪张是目标。
- 前端**不得**显示任何内部 key（服务端也不下发）。
- 刷新页面会重新开局（草稿不持久化），这是当前范围。

### POST /api/analyze

请求：

```json
{"text":"两组每周都比上周多做了题。A 到第 4 周才第一次超过 B。",
 "mode":"auto|online|local|manual", "manual_facts":[{"type":"...","params":{}}],
 "followup":false}
```

- `mode` 省略 = auto：有在线模型用 online，否则 local。
- `followup:true` 每局最多一次；超过返回 429 `{"code":"followup_used"}`。
- `text` 最多 800 字，空文本 400 `{"code":"empty_text"}`；无会话 409 `{"code":"no_round"}`。
- `mode:"manual"` 时以 `manual_facts` 为准（`text` 仍要非空，可为原讲稿）。

响应：

```json
{"status":"ambiguous|unique|zero|unparsed",
 "mode_used":"local","mode_label":"本地规则（离线兜底）","fallback":null,
 "facts":[{"type":"weekly_trend","params":{},"text":"两组每周都比上一周高",
           "quote":"两组每周都比上周多做了题"}],
 "unsupported":["无法判断的子句"],
 "remaining":["甲","乙"],
 "candidates":[
   {"slot":"甲","series":{"A":[2,4,7,10,13],"B":[4,5,8,9,11]},"holds":true,
    "checks":[{"text":"...","holds":true,"weeks":[4],
               "readings":"第 4 周 A=10、B=9","why":"第 1–3 周 A 均未超过 B；第 4 周 A=10 > B=9"}],
    "supports":[...同上...],"excludes":[]},
   {"slot":"乙","holds":false,"checks":[...],"supports":[],"excludes":[...]}],
 "ask":{"fact":{...},"question":"搭档还分不清：A 组第一次超过 B 组是在第几周？",
        "options":[{"label":"第 3 周","sentence":"A 组到第 3 周才首次超过 B 组。"},
                   {"label":"第 4 周","sentence":"A 组到第 4 周才首次超过 B 组。"}],
        "basis":"剩下的候选图在「首次反超周次」上不同。","followup_left":1},
 "zero_reason":{"summary":"...","facts":[{"text":"...","quote":"...",
   "per_candidate":[{"key":"A","fail_why":"...","weeks":[1,2,3]}, "..."]}],"hint":"..."},
 "suggestions":["..."],
 "followup_left":1,"analysis_count":2,"analysis_index":2,
 "added_text":"A 到第 4 周才第一次超过 B。","is_followup":false}
```

- `candidates[].series` 与 round 响应同形，前端据此画候选图并在证据周次上高亮。
- `status:"unparsed"` 时 `remaining` 为两张（不得排除任何候选），候选 `holds:null`，
  `ask:null`；页面显示「这句话还无法判断」+ 改稿/手动模式建议。
- `ask` 可能为 null（只剩一张、零张或追问已用完）。
- `zero_reason` 只在 status=zero 时非空；`fail_why` 中的 key 是内部顺序标识，
  前端**不得**显示，只能按数组顺序映射回甲/乙（与 `candidates` 数组顺序一致）。
  ⚠️ 注意：`zero_reason.facts[].per_candidate` 的 key 是候选的内部顺序，
  与页面甲/乙的对应关系**不可假设**；前端应优先用 `candidates[].excludes[].why`
  展示反证，`zero_reason` 只作补充。

### POST /api/reveal（至少分析过一次）

```json
{"target_slot":"乙","target_label":"晚反超",
 "target_series":{"A":[2,4,7,10,13],"B":[4,5,8,9,11]},
 "outcome":"unique_target|ambiguous|wrong_target|zero","outcome_label":"锁定成功：...",
 "matched":["乙"],"first_remaining":["甲","乙"],"latest_remaining":["乙"],
 "analysis_count":2,
 "history":[{"n":1,"added":"两组每周都比上周多做了题。","remaining":["甲","乙"],
             "status":"ambiguous","mode_used":"local","heard":[...],"is_followup":false}, ...]}
```
无分析时 409 `{"code":"no_analysis"}`。

### 演示脚本

- `POST /api/demo/round` → 与 `/api/round` 相同的响应，另 `"demo":true`。
  固定：第 1 套题、目标 =「晚反超」、甲=早反超、乙=晚反超。
- `GET /api/demo` → `{"set_id":"trend_cross","target_fixed":true,"note":"...",
  "steps":[{"id":"ambiguous","title":"一句共有走势","text":"...","expect":"..."},
           {"id":"distinguish",...},{"id":"contradict",...}]}`。

### /api/_debug/*（仅 --debug）

- `POST /api/_debug/round`：`{"set_id","target_key":"A|B","order":["A","B"]}` 强制一局。
- `GET /api/_debug/session`：`{"session":{"set_id","target_key","order","followups_used",
  "analysis_count","demo"}}`。
- `GET /api/_debug/last_llm_request`：`{"request":{"url","body"},"log":[...]}`，
  `body` 即实际发往模型的请求正文（隔离验收比对用）。
- `POST /api/_debug/reset_llm_log`：清空记录。

## 4. 页面视觉与实现要求

- 不用框架、不用 CDN、不做构建；`app.js` 直接 `fetch`；`index.html` 引用
  `./web/style.css`、`./web/app.js`（服务端把 `/web/*` 映射到 `web/` 目录）。
- 配色沿用图卡：主色深蓝 `#243b53`，辅助灰蓝 `#8b9bb4`，浅底 `#f5f7fa`，
  强调色用于证据高亮（如 `#0f766e` 青绿）和排除/警告（`#b45309` 琥珀）。
- 中文排版：系统字体栈，标题 20–24px，正文 14–15px，行高 1.6。
- 图表自绘：x 轴 5 个离散周，y 轴 0–y_max 每 2 一格；A 组深蓝实线圆点，
  B 组灰蓝虚线方点；标题「每周完成练习数（道）」，图例右上。
  证据高亮：在对应 x 位置画竖向半透明色带 + 加粗点，并在卡内文字列出周次读数。
- 所有交互按钮有 disabled/hover/focus 状态；分析请求期间按钮 loading 防重复提交。
- 不用 `alert`；错误用页面内提示条。
- 从 `/api/round` 得到的数据里 `series` 只有 A/B 键，不能出现「甲是晚反超」这类答案文案；
  `target_label` 只在 reveal 后显示。

## 5. 验收命令（前端任务自测用）

```bash
# 服务已由 Lead 启动在 8787；自己另起用 8790，避免互相影响
python3 app.py --port 8790 --debug

# 首屏截图（1440 宽）
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --disable-gpu --hide-scrollbars \
  --screenshot=demo/docs/evidence/web-desktop-initial.png \
  --window-size=1440,1200 http://127.0.0.1:8790/

# 手机宽度截图
... --screenshot=.../web-mobile-initial.png --window-size=390,1600 http://127.0.0.1:8790/
```

交互状态无法只靠首屏截图验证：请用 `--virtual-time-budget=5000` 或先手动点一遍，
确认「多解追问 → 补句唯一 → 改稿零匹配 → 揭晓 → 重开」全程可用；把至少
`initial / ambiguous / unique / zero / reveal` 五个状态各截一张图，存
`demo/docs/evidence/web-*.png`。
