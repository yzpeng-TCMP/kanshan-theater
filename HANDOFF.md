# 知乎黑客松 S3 交接

更新于 2026 年 12 月 6 日。**已定题《立场人生》，赛道为 AI × 知识与探索。** 新方案首演议题为高额彩礼，第 1 轮 `generation/` 两幕生成模块（含 DeepSeek `deepseek-flash` 真模型 `low` 轻思考 3/3 实测封板）与第 2 轮 `player_web/` 前端界面、小剧场 11/11 美术素材及本地 360px 样例预览均已完成（旧案摘要见[旧版归档](project_F_立场人生/docs/old_version.md)）。

## 当前入口

- 接手开发时先读[《立场人生》项目交接](project_F_立场人生/handoff.md)，按[生成版开工判断](project_F_立场人生/开发流程.md#生成版-demo-的开工判断)确认本轮完成条件。[项目 README](project_F_立场人生/README.md)提供生成版底座启动与冒烟测试命令。
- 往届项目和上游设计依据见[换位圆桌复核](<Project planning/知乎黑客松S3_换位圆桌复核与方案.md>)及[参赛定题建议](<Project planning/立场人生_参赛定题建议.md>)。I、J 的早期 Demo 与验收留在各自目录，可按[I 的 README](project_I_这两个数能比吗/README.md)和[J 的 README](project_J_背对背讲图/demo/README.md)复跑。

## 验证与待办

- **已验证**。已完成《立场人生》目录瘦身与旧案归档（[旧版归档摘要](project_F_立场人生/docs/old_version.md)）、第 1 轮 `generation/` DeepSeek 真模型三档对比实测与 `low` 默认档封板（两侧首票 `ready` + `gap-example-01` 缺口 3/3 通过，数据记入[验收记录](project_F_立场人生/docs/验收记录.md)）、第 2 轮 `player_web/` 玩家网页与小剧场 11 项美术素材接入、候场等待页 AI Thinking 计时与轮询升级及 `360×780` / `1280×800` 浏览器走查（`pytest` 全套 36 项通过），并已启用单文件 40 KB 提交前检查。
- **当前任务**。进入第 3 轮集成：`sources/`（知乎在线取材与首演快照）、`app.py`（SQLite WAL 持久层 + 消费线程 + 首演缓存 + `Dockerfile`），上线 **Sealos 国内区**并实测真实后端候场轮询跳转、默认域名与移动端/微信可达性（**方案 A**：Flask + SQLite 持久盘 + Sealos 国内区 + DeepSeek ¥100 预算；香港轻量服务器兜底）。[技术选型](project_F_立场人生/docs/decisions-tech.md) · [技术架构](project_F_立场人生/docs/技术架构与并行开发.md) · [开发任务书](project_F_立场人生/docs/开发任务书_AI生成两幕.md) · [首组材料](project_F_立场人生/docs/首演取材_高额彩礼.md)
- **交付窗口**。作品提报为 12 月 5 日 10:00 至 12 月 7 日 10:00（北京时间）。[S3 官方指南](https://hackathon-s3.event.zhihu.com/)
