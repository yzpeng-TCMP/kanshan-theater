# 知乎黑客松 S3 交接

更新于 2026 年 12 月 6 日。**已定题《立场人生》，赛道为 AI × 知识与探索。** 第 1–4 轮研发、全 6 页玩家视角 UI 精修与上线前 3 项收口均已完成（`generation/` DeepSeek 3/3 实测、`player_web/` 小剧场 11/11 美术素材、`sources/` 陌生知乎链接 `question answers` + `search zhihu` 补全文、`storage/` SQLite WAL 持久化与内置首演预热种子、`Dockerfile` + GitHub Actions 零本地 Docker 自动构建 GHCR 镜像），离线全套测试 **70/70 通过**（旧案摘要见[旧版归档](project_F_立场人生/docs/old_version.md)）。

## 当前入口

- 接手开发时先读[《立场人生》项目交接](project_F_立场人生/handoff.md)，按[生成版开工判断](project_F_立场人生/开发流程.md#生成版-demo-的开工判断)确认本轮完成条件。[项目 README](project_F_立场人生/README.md)提供本地运行、GitHub Actions → GHCR 零本地 Docker 镜像构建与 Sealos 国内区部署清单。
- 往届项目和上游设计依据见[换位圆桌复核](<Project planning/知乎黑客松S3_换位圆桌复核与方案.md>)及[参赛定题建议](<Project planning/立场人生_参赛定题建议.md>)。I、J 的早期 Demo 与验收留在各自目录，可按[I 的 README](project_I_这两个数能比吗/README.md)和[J 的 README](project_J_背对背讲图/demo/README.md)复跑。

## 验证与待办

- **已验证**。已完成《立场人生》旧案归档（[旧版归档摘要](project_F_立场人生/docs/old_version.md)）、第 1 轮 `generation/` DeepSeek 真模型三档对比实测与 `low` 默认档 3/3 通过、第 2 轮 `player_web/` 玩家网页与小剧场 11/11 素材及全 6 页玩家视角 UI/宣传主图精修（`360×780`/`1280×800` 全流程浏览器走查 6/6 通过）、第 3 轮 SQLite WAL + 后台消费全栈集成，以及第 4 轮上线前 3 项收口（`question answers` 仅返摘要的 P0 阻断修复为 `search zhihu` 补全文、内置首演两侧脱敏校验种子至容器 `PREWARM_SEEDS_DIR=/app/sources/seeds`、新增 `.github/workflows/build-standpoint-image.yml` 零本地 Docker 构建 GHCR 镜像）；离线全套测试 **`70 passed in 1.07s`**、工作流 YAML 语法校验通过、所有单文件 `< 40 KB`（详见[验收记录](project_F_立场人生/docs/验收记录.md)）。
- **当前任务**。推送 `main` 触发 GitHub Actions 产出 `ghcr.io/<用户名>/standpoint-life:latest` 并设为 Public，按 [README](project_F_立场人生/README.md) 部署至 **Sealos 国内区**（方案 A：单实例 + `/app/instance` PVC + DeepSeek ¥100 预算；香港轻量服务器兜底），完成公网首演零等待、真实陌生知乎链接联机、以及大陆手机 4G/5G 无痕浏览器与微信内置浏览器实机验收。[技术选型](project_F_立场人生/docs/decisions-tech.md) · [技术架构](project_F_立场人生/docs/技术架构与并行开发.md) · [开发任务书](project_F_立场人生/docs/开发任务书_AI生成两幕.md) · [首组材料](project_F_立场人生/docs/首演取材_高额彩礼.md)
- **交付窗口**。作品提报为 12 月 5 日 10:00 至 12 月 7 日 10:00（北京时间）。[S3 官方指南](https://hackathon-s3.event.zhihu.com/)
