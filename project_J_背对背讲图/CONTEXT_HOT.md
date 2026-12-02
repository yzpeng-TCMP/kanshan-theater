# CONTEXT_HOT · 背对背讲图 Demo（热数据，每次会话必读）

更新：2026-12-02 17:38。只放当前状态，**不超过 100 行**。历史与背景见 [CONTEXT_COLD.md](CONTEXT_COLD.md)。

## 当前唯一任务

**Demo 开发已完成**（本会话范围）：可本地运行、可演示、可复验。下一阶段是公网部署、真实模型实测与真实试玩采集。

## 最近完成的关键产出

1. `demo/` 完整可运行：`python3 demo/app.py` 起单页服务；3 套自制双折线题、12 种关系事实、候选择优与周次证据、追问/改稿/揭晓；在线模型 / 本地规则 / 手动选关系三种模式如实标注。
2. 前端完成并验收：左右背对背、SVG 证据高亮、90 秒演示条、手动关系勾选；桌面 1440 与 390px 模拟均无溢出，11 张状态截图在 `demo/docs/evidence/`。
3. 独立验收全过：`python3 -m unittest discover -s tests -v` → **51/51 OK**；`python3 eval/isolation_check.py` → **PASS 9/9**（四组模型请求正文逐字相同）；模型 6 用例如实 `skipped_no_model`（无 Key，**未验证**）。
4. 验收事实已写回 `demo/docs/ACCEPTANCE.md`（90 秒六步、复验命令、截图索引、延迟与未验证项）。

## 当前开放的阻塞 / 已知陷阱

- **在线模型未实测**：本机没有 `ZJ_MODEL_*` Key；`eval/model_report.json` 为 `verified:false`，禁止写成模型通过。
- **本地规则泛化有限**：留出集基线 4/6（`eval/cases_holdout.json`，未调参）；超出关系词典会显示「这句话还无法判断」。
- **公网部署未做**：当前仅本机/局域网；手机真机与移动网络未验，390px 只是浏览器尺寸模拟。
- **真人 90 秒计时未做**：验收单只记录开发侧脚本化复跑，不得当作真人数据。
- **试玩原话未采集**：现有验收句来自 `试讲/复盘与核对.md` 与团队自制留出集。
- 陷阱：`zero_reason.facts[].per_candidate[].key` 是内部顺序标识，不能当甲/乙展示；前端用 `candidates[].excludes`。
- 陷阱：`/api/round` 的 `candidates` 是随机槽位；`speaker_target.series` 只给讲者左栏，揭晓前不得在搭档面板标记目标身份。
- 刷新页面即新开一局，草稿不持久化；这是当前范围。
- 前端截图注意：本机 headless 最小窗宽 500px，`--window-size=390` 会假裁切，需用 CDP 设备模拟。

## 本次必须遵守的硬约束

- **揭晓前不向搭档面板与模型暴露目标身份**：`/api/round` 可下发 `speaker_target.series` 供讲者渲染，但不得含 `target_slot/target_label/target_key`；只有 `/api/reveal` 揭晓；发给模型的正文只由 `engine.build_llm_messages(讲稿)` 生成。
- 只用 Python 3 标准库 + 原生前端；不引第三方依赖、不引 CDN、不做构建。
- 三种模式必须如实标注；模型失败要显示兜底原因，不得伪装成在线结果。
- 数据只用团队自制练习数据；不得声称来自真实班级成绩。原始 `试讲/`、`图卡/` 只读。
- 冷热分离：本文件只写当前状态；背景/历史/决策写 `CONTEXT_COLD.md`；不把过程日志塞进 HOT。
- 交付文档只写「决策」和「事实」，不写开发过程。

## 关键入口

- 启动：`cd project_J_背对背讲图/demo && python3 app.py --port 8787 --debug`
- 验收入口：`demo/docs/ACCEPTANCE.md`（90 秒 + 复验命令）· `demo/tests/` · `demo/eval/`
- 接口契约：`demo/docs/CONTRACT.md`；运行说明：`demo/README.md`
- 冷数据：`CONTEXT_COLD.md`；项目来源与四天计划：`project_handoff.md`
- 原始试玩材料（只读）：`试讲/讲者卡.md`、`试讲/听众卡.md`、`试讲/复盘与核对.md`、`试讲/图卡/`
- 赛事范围来源：`<../Project planning/知乎黑客松S3参赛选题短名单_2026-11-21.md>` 的 J 节

## 下一步（按优先级）

1. 公网部署单页 + 后端入口（Key 只放服务端环境变量），用手机移动网络复跑 `ACCEPTANCE.md` 并补截图。
2. 配置 `ZJ_MODEL_*` 后运行 `python3 eval/run_eval.py`，把模型 6 用例结果写回 `ACCEPTANCE.md` 与 `CONTEXT_COLD.md` §5；未达标保留本地/手动降级说明。
3. 找真实试用者按 `ACCEPTANCE.md` 跑一次 90 秒，记录原话与耗时；用真实原话补充/替换模型用例。
4. 定稿产品说明与提交材料，突出「另一张同样成立的图」这一差异点。
