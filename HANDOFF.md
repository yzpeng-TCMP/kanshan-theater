# 知乎黑客松 S3 交接

更新于 2026 年 12 月 7 日。**已定题并正式更名为《逆转辩驳-看山小剧场》（工程目录已规范重命名为 `src/`），赛道为 AI × 知识与探索。** 第 1–4 轮研发、全 6 页玩家视角 UI 精修、上线前 3 项收口、品牌统一更名与开源仓库结构规范化均已完成（`generation/` DeepSeek 3/3 实测、`player_web/` 小剧场 11/11 美术素材、`sources/` 陌生知乎链接 `question answers` + `search zhihu` 补全文、`storage/` SQLite WAL 持久化与内置首演预热种子、`Dockerfile` + GitHub Actions 零本地 Docker 自动构建 GHCR 镜像），离线全套测试 **70/70 通过**（旧案摘要见[旧版归档](src/docs/old_version.md)）。

## 当前入口

- 接手开发时先读[项目交接](src/handoff.md)，按[生成版开工判断](src/开发流程.md#生成版-demo-的开工判断)确认本轮完成条件。参赛材料见[仓库总览](README.md)与[产品说明计划书](产品说明计划书.md)，[应用 README](src/README.md)提供本地运行、GitHub Actions → GHCR 零本地 Docker 镜像构建与 Sealos 国内区部署清单。

## 验证与待办

- **已验证**。已完成《立场人生》旧案归档（[旧版归档摘要](src/docs/old_version.md)）、第 1 轮 `generation/` DeepSeek 真模型三档对比实测与 `low` 默认档 3/3 通过、第 2 轮 `player_web/` 玩家网页与小剧场 11/11 素材及全 6 页玩家视角 UI/宣传主图精修（`360×780`/`1280×800` 全流程浏览器走查 6/6 通过）、第 3 轮 SQLite WAL + 后台消费全栈集成、第 4 轮上线前 3 项收口（`question answers` 仅返摘要的 P0 阻断修复为 `search zhihu` 补全文、内置首演两侧脱敏校验种子至容器 `PREWARM_SEEDS_DIR=/app/sources/seeds`、新增 `.github/workflows/build-standpoint-image.yml` 零本地 Docker 构建 GHCR 镜像）、公开前全历史密钥安全审计（零真实密钥泄露）与 `src/` 工程目录规范化，以及参赛版 [README.md](README.md) 与 [产品说明计划书.md](产品说明计划书.md) 编写；离线全套测试 **70 passed**、工作流 YAML 语法校验通过、所有单文件 `< 40 KB`（详见[验收记录](src/docs/验收记录.md)）。
- **当前任务**。`src/` 规范化已推送至 `origin/main`（`6f0815e`），在 GitHub Actions 确认 `ghcr.io/yzpeng-tcmp/standpoint-life:latest` 构建成功并在 GitHub Packages 设为 Public；随后按 [src/README.md](src/README.md) 部署至 **Sealos 国内区**（方案 A：单实例 + `/app/instance` PVC + DeepSeek ¥100 预算；香港轻量服务器兜底），完成公网 5 项实机终验后，将公网 HTTPS 链接回填至 [README.md](README.md) 与 [产品说明计划书.md](产品说明计划书.md) 并于 12 月 7 日 10:00 前完成 S3 官方提报（免登录版本回调地址留空；建议补录 60–90 秒演示视频）。[技术选型](src/docs/decisions-tech.md) · [技术架构](src/docs/技术架构与并行开发.md) · [开发任务书](src/docs/开发任务书_AI生成两幕.md) · [首组材料](src/docs/首演取材_高额彩礼.md)
- **交付窗口**。作品提报为 12 月 5 日 10:00 至 12 月 7 日 10:00（北京时间）。[S3 官方指南](https://hackathon-s3.event.zhihu.com/)
