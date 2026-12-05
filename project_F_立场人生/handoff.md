# 立场人生 · 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位本轮任务。

更新于 2026 年 12 月 6 日。参赛赛道为 AI × 知识与探索。第 1 轮两幕生成校验模块（含 DeepSeek `deepseek-flash` 真模型三档实测与 `low` 轻思考默认封板）、第 2 轮玩家网页（含模拟小剧场 11/11 美术素材、360px 本地样例预览与候场等待页“AI Thinking / 预计半分钟”计时及自动轮询）均已完成；下一步直接进入第 3 轮 SQLite + 知乎取材 + Sealos 集成。

## 当前状态

- **已完成瘦身清理**：旧版 v3.0 权重设计及社团投诉旧 Demo（`engine.py`、`ai.py`、`cases/club_report.json`、旧业务模板及旧测试）已移除，摘要归档于[旧版归档摘要](docs/old_version.md)（完整代码在提交 `ee9b3a2`）。
- **第 1 轮两幕生成模块已封板（真模型实测 3/3 通过）**：已完成 [generation/](generation/__init__.py)（Version 1 Schema、领域/复核校验、DeepSeek OpenAI 兼容客户端、CLI 联调入口）；经三档实测对比，DeepSeek 默认参数定型为 `DEFAULT_MAX_TOKENS=16384` + `DEEPSEEK_THINKING=low`（`reasoning_effort="low"`），`high-bride-price-pay`（`ready`）、`high-bride-price-talk`（`ready`，32.5s）、`gap-example-01`（`insufficient_material`，17.6s）3/3 通过，详见[验收记录](docs/验收记录.md)；非原则性背景允许合理推断的产品取舍已回写[产品决策](docs/decisions-product.md)。
- **第 2 轮玩家网页与候场等待体验已完成**：[player_web/](player_web/__init__.py)、[templates/generated/](templates/generated/waiting.html)、[static/generated/](static/generated/theater.js)（含[模拟小剧场 8 张舞台图与 3 个切幕 GIF](static/generated/theater/manifest.json)）已接入 `/play` 本地预览（完成 `de-slop` 精简），并升级候场等待页：新增暖色剧场风 `AI Thinking` 呼吸提示、20～35 秒预期说明、“后续切幕瞬间切换”安心文案、无虚假百分比的三段推进计时（0–8s / 8–20s / 20s+ / >45s）及真实模式 `2.5s` 温和轮询自动跳转（`ready` 保留 `enter_act1` 转场，预览模式不自动跳走），同时为 `/play/result/<req_id>` 补齐 `pending` 安全回跳；已通过 `360×780` 与 `1280×800` 浏览器走查，`tests/` 全套 **36 项**用例通过（`0.74s`）。
- **技术路线已定（方案 A）**：详见[技术选型决策](docs/decisions-tech.md)与[技术架构与并行开发](docs/技术架构与并行开发.md)——沿用 Python + Flask + `sqlite3`（WAL 持久卷），部署用 `gunicorn` + `Dockerfile` 托管至 **Sealos 公有云中国大陆区**（香港轻量服务器 + 自购域名为同镜像备选），大模型用 DeepSeek（¥100 预算）。
- **防膨胀门禁已就绪**：仓库提交前钩子校验 `project_F_立场人生/` 下待提交文本/代码单文件不超过 `40 KB`。

## 随后做什么

1. **进入第 3 轮 SQLite + 知乎取材 + Sealos 集成**：按[技术架构与并行开发](docs/技术架构与并行开发.md)推进 `sources/`（知乎在线取材与首演快照）、`app.py`（`sqlite3` WAL 持久化 + 单工作进程消费者线程 + 同首票/首演预热缓存 + `Dockerfile`），将 `StaticPreviewBackend` 替换为真实持久层并端到端实测候场页真实轮询自动跳转。
2. **公网部署与端到端复验**：容器首版上线 Sealos 国内区后，实测大陆手机 4G/5G 无痕浏览器、微信内置浏览器打开情况、容器内 `zhihu-cli` 及 DeepSeek 耗时用量；若默认域名受微信拦截，按方案 B 切至香港轻量服务器 + 自购域名。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据写入[验收记录](docs/验收记录.md)，启动与测试见 [README](README.md)。
