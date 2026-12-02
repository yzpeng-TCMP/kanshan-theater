# 知乎黑客松 S3 交接

更新于 2026 年 12 月 2 日。当前阶段是**定题**。I 与 J 均有本地 Demo，用户优先考虑 F《换位圆桌》。
定题后由你独立负责选中项目的前后端、模型接入、测试、部署和提交材料。

## 当前入口

- [README · 今晚怎么玩、怎样定题](README.md) 是双人试玩入口，含空白定题记录。每题的试玩角色、材料、Demo、开发排期和验收标准在各自交接页。
- [I · 这两个数能比吗？](project_I_这两个数能比吗/project_handoff.md) 已备两轮角色卡。第一轮据深圳公开统计撰稿，第二轮换人核对自制校园简报。
- [I 的网页 Demo](project_I_这两个数能比吗/README.md) 已可本地运行：启动 `cd "project_I_这两个数能比吗" && python3 app/server.py` → <http://127.0.0.1:8765>。当前状态见 [I HANDOFF](project_I_这两个数能比吗/HANDOFF.md)，证据见 [I 验收记录](project_I_这两个数能比吗/docs/验收记录.md)。
- [J · 背对背讲图](project_J_背对背讲图/project_handoff.md) 已备两轮分屏图卡；**网页 Demo 已可本地运行**：[demo/README.md](project_J_背对背讲图/demo/README.md)。启动：`cd project_J_背对背讲图/demo && python3 app.py --port 8787 --debug`。
- J 的当前状态与阻塞见 [CONTEXT_HOT.md](project_J_背对背讲图/CONTEXT_HOT.md)，背景/决策/验收事实见 [CONTEXT_COLD.md](project_J_背对背讲图/CONTEXT_COLD.md)。
- [F · 换位圆桌往届复核与首版方案](<Project planning/知乎黑客松S3_换位圆桌复核与方案.md>) 已完成。首版设想是同一人在另一方处境下复答同一道决定，再用来源和一条新条件验证理解。
- 范围依据见[11 月 21 日选题短名单](<Project planning/知乎黑客松S3参赛选题短名单_2026-11-21.md>)。

## 验证与待办

- 纸面材料已核对：I 对照统计公报和年报并复算校园迁移题；J 的 8 句对照、多解/唯一/零解依据已复核。原文与自制数据分别标注。
- I Demo 已从实际入口复跑（12/2）：pytest **62 passed**；浏览器 E2E **35/35**；独立复核两轮实测四条硬标准全过，7 项问题已修复、复验 7/7 通过，另修复 1 项低风险同比年份误报。证据见 [I 验收记录](project_I_这两个数能比吗/docs/验收记录.md) 与 [独立复核](project_I_这两个数能比吗/docs/独立复核.md)。
- J Demo 已从实际入口复跑（12/2）：引擎+接口 51/51 测试通过；隔离四组模型请求正文逐字相同（需 `--debug` + 测试替身）；前端五状态、9 步点击流程、390px 模拟与截图通过。证据见 [demo/docs/ACCEPTANCE.md](project_J_背对背讲图/demo/docs/ACCEPTANCE.md) 与 [demo/docs/evidence](project_J_背对背讲图/demo/docs/evidence)。
- 仍未验证（两题共同）：在线模型真实效果（本机无 Key）、真人试玩原话与计时、公网 URL、手机真机/移动网络。I 另需在公网前补模型路径实测；J 另需补在线模型 6 用例。
- **下一项任务**是纸测 F 的一次同题换位。对照直接读卡和进角色做选择后的复述，留下一条真实原话作为定题依据。F 目前处于策划阶段，代码及真人验证待开始。
