# 逆转辩驳-看山小剧场

知乎黑客松 S3（**AI × 知识与探索**）参赛作品。

![《逆转辩驳-看山小剧场》宣传主图](project_F_立场人生/static/generated/theater/cover_capsule.png)

> 分歧总是存在的，但人们从未放弃过互相理解的尝试。用一个小剧场，去体验对方的一小段人生吧！

## 项目简介

《逆转辩驳-看山小剧场》（内部工程目录保留为 `project_F_立场人生/`）是一款围绕知乎争议话题打造的 **AI 两幕换位体验小剧场**：

- **先投首票，走进相反立场**：读者从首演议题（高额彩礼）或任意粘贴的知乎问题链接出发，先凭直觉投出首票（理由选填），随后以持相反立场当事人的视角经历连续两幕抉择。
- **开局固定两幕 + 独立出处复核**：服务端在开局前调用 DeepSeek 生成并经独立复核校验固定整局两幕与 4 条可达路径，严格区分原作者自述（`reported`）、合理推断（`inferred`）与未知项（`still_unknown`），严防跨户混写与提前剧透；终幕可逐条回查知乎原文链接。
- **零等待首演 + 陌生知乎问题在线取材**：内置首演预热池支持标准首票零等待开场；粘贴陌生知乎链接时由服务端通过 `zhihu-cli`（`question answers` + `search zhihu` 补全文）取材并缓存至 SQLite WAL。

## 快速入口

- **应用代码、本地启动与 Sealos 公网部署清单**：[project_F_立场人生/README.md](project_F_立场人生/README.md)
- **项目交接与最新状态**：[HANDOFF.md](HANDOFF.md) · [project_F_立场人生/handoff.md](project_F_立场人生/handoff.md)
- **验收证据与技术架构**：[验收记录](project_F_立场人生/docs/验收记录.md) · [技术架构与并行开发](project_F_立场人生/docs/技术架构与并行开发.md)
- **云端容器自动构建**：[.github/workflows/build-standpoint-image.yml](.github/workflows/build-standpoint-image.yml)
