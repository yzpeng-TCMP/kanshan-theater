# 知乎黑客松 S3 交接

更新于 2026 年 12 月 7 日。**《逆转辩驳-看山小剧场》（工程目录 `src/`，赛道：AI × 知识与探索）最新改动为鲜明化首演题干与首票立场、补齐换位扮演男女方预告、消除终幕及首演剧本「对方」指代歧义**。双侧首演更新为 `v6` 种子，终幕明确标注「你扮演『角色名』时的顾虑」。离线自动化测试 **76/76 通过**。[验收记录](src/docs/验收记录.md)

## 当前入口

- 接手开发时先读[项目交接](src/handoff.md)，核对[验收记录](src/docs/验收记录.md)末尾最新条目。参赛材料见[仓库总览](README.md)与[产品说明计划书](产品说明计划书.md)（首屏已置顶「评委 90 秒快速体验指南」），[应用 README](src/README.md)提供本地运行、离线测试、GHCR 云端构建与 Sealos 国内区部署清单。

## 当前状态、验证结论与待办

- **本地已验证完成**：
  - 两侧首演种子通过契约与领域校验，`debut_pay_first.json`（`game_debut_pay_v6_9a33`，男方 `e1` 筹款）和 `debut_renegotiate.json`（`game_debut_talk_e2_v6`，另一户家庭女方 `e2` 第二次沟通）共八条路径通过离线验收。
  - 在含旧种子与进行中旧局的 SQLite 测试库导入新版后，新会话命中新版，旧局原有处境和折叠顾虑均可查看，并可继续走完两幕。
  - 本地 Chrome 在手机 `360×780` 与桌面 `1280×800` 各复验双侧新版终幕，核对短标题、第二人称顾虑、知乎原文和回放跳转。第二幕双侧八条路径的前轮验收仍可查。[验收记录](src/docs/验收记录.md)
- **本地提报封面**。[基础图加幕布版](cover_art_design/kanshan_debate_cover_capsule_16x9_curtain_original_panel.png)以指定的[基础封面](cover_art_design/kanshan_debate_cover_capsule_16x9.png)为底，叠加酒红色幕布透明层。已核验 PNG 为 1856 × 1044（16:9），右下白线 75 个抽样像素与基础图一致。
- **本地图标**。[聚光灯大角色版](cover_art_design/kanshan_theater_icon_spotlight_large_character.png)放大角色的头部和上身，保留幕布、票券与指向手势。已核验为 1024 × 1024 PNG，缩至 64 × 64 像素后表情仍清楚可辨。
- **当前线上状态**。终幕文案调整仅在本地，尚待推送、滚动更新与公网复验。本地跟踪引用 `origin/main` 为 `d3a7fc2`。公网入口为 [Sealos 北京区](https://kanshan-ghfikrvy.sealosbja.site)。
- **待负责人完成的下一步**：
  1. 执行 `git push origin main` 触发 GHCR 镜像构建，待新镜像就绪后在 Sealos 保留 `/app/instance` PVC 滚动更新并公网复验双侧首演（确认新会话命中新版、旧局可续玩）；
  2. 在大陆手机 4G/5G 无痕浏览器与微信内置浏览器实机打开公网链接确认可达性；
  3. 执行三人手机独立试玩任务并单列汇总真人反馈（与工程验收分开报告）；
  4. 于 **北京时间 2026 年 12 月 7 日 10:00 前**（至少留出最后一小时做公网复验与提报）在 [S3 官方指南](https://hackathon-s3.event.zhihu.com/) 完成作品提报。
