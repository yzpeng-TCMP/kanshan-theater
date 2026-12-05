# 知乎黑客松 S3 交接

更新于 2026 年 12 月 6 日。**已定题《立场人生》，赛道为 AI × 知识与探索。** 新方案第 1 轮 `generation/`（DeepSeek `low` 轻思考 3/3 实测封板）、第 2 轮 `player_web/` 小剧场前端与 11/11 美术素材、第 3 轮全栈集成（知乎取材 `sources/` + SQLite WAL 持久化与后台消费线程 `storage/` + 真实 `app.py` 闭环 + `Dockerfile` 容器封装）均已完成并通过 65/65 离线自动化测试（旧案摘要见[旧版归档](project_F_立场人生/docs/old_version.md)）。

## 当前入口

- 接手开发时先读[《立场人生》项目交接](project_F_立场人生/handoff.md)，按[生成版开工判断](project_F_立场人生/开发流程.md#生成版-demo-的开工判断)确认本轮完成条件。[项目 README](project_F_立场人生/README.md)提供本地运行、首演预热、Docker 构建与 Sealos 国内区部署清单。
- 往届项目和上游设计依据见[换位圆桌复核](<Project planning/知乎黑客松S3_换位圆桌复核与方案.md>)及[参赛定题建议](<Project planning/立场人生_参赛定题建议.md>)。I、J 的早期 Demo 与验收留在各自目录，可按[I 的 README](project_I_这两个数能比吗/README.md)和[J 的 README](project_J_背对背讲图/demo/README.md)复跑。

## 验证与待办

- **已验证**。已完成《立场人生》旧案归档（[旧版归档摘要](project_F_立场人生/docs/old_version.md)）、第 1 轮 `generation/` DeepSeek 真模型三档对比实测与 `low` 默认档 3/3 通过、第 2 轮 `player_web/` 玩家网页与小剧场 11/11 素材及 `360×780`/`1280×800` 浏览器走查，以及第 3 轮 `sources/`（首演零额度 `curated` + 陌生知乎链接取材与 SQLite 缓存）、`storage/`（SQLite WAL + 单进程后台消费线程 + 防重幂等 + 双会话隔离 + 重启续玩 + 首演零等待预热复用）与 `Dockerfile` 容器化改造；离线全套测试 **`65 passed in 0.98s`**、真实非预览启动 `/healthz`（`sqlite-wal` + `worker_running=True`）冒烟通过、所有单文件 `< 40 KB`（详见[验收记录](project_F_立场人生/docs/验收记录.md)）。
- **当前任务**。按 [README](project_F_立场人生/README.md) 构建生产容器镜像并上线 **Sealos 国内区**（方案 A：单实例 + `/app/instance` PVC + DeepSeek ¥100 预算；香港轻量服务器兜底），完成本地/公网真实 DeepSeek + 知乎链接端到端实测、容器内 `zhihu-cli` 核验，以及大陆手机 4G/5G 无痕浏览器与微信内置浏览器可达性验收。[技术选型](project_F_立场人生/docs/decisions-tech.md) · [技术架构](project_F_立场人生/docs/技术架构与并行开发.md) · [开发任务书](project_F_立场人生/docs/开发任务书_AI生成两幕.md) · [首组材料](project_F_立场人生/docs/首演取材_高额彩礼.md)
- **交付窗口**。作品提报为 12 月 5 日 10:00 至 12 月 7 日 10:00（北京时间）。[S3 官方指南](https://hackathon-s3.event.zhihu.com/)
