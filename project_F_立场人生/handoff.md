# 立场人生 · 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位本轮任务。

更新于 2026 年 12 月 6 日。参赛赛道为 AI × 知识与探索。第 1 轮两幕生成校验模块与第 2 轮玩家网页（含模拟小剧场 11/11 美术素材与 360px 本地样例预览）已完成；尚待补齐第 1 轮 DeepSeek 真模型实测后，进入第 3 轮 SQLite + Sealos 集成。

## 当前状态

- **已完成瘦身清理**：旧版 v3.0 权重设计及社团投诉旧 Demo（`engine.py`、`ai.py`、`cases/club_report.json`、旧业务模板及旧测试）已移除，摘要归档于[旧版归档摘要](docs/old_version.md)（完整代码在提交 `ee9b3a2`）。
- **第 1 轮两幕生成模块已就绪（离线测试通过，待真模型实测）**：已完成 [generation/](generation/__init__.py)（Version 1 Schema、领域/复核校验、DeepSeek OpenAI 兼容客户端、CLI 联调入口）及离线契约测试；真实 DeepSeek 密钥联调与耗时/用量记录待执行。
- **第 2 轮玩家网页与本地样例预览已完成**：[player_web/](player_web/__init__.py)、[templates/generated/](templates/generated/ballot.html)、[static/generated/](static/generated/generated.css)（含[模拟小剧场 8 张舞台图与 3 个切幕 GIF](static/generated/theater/manifest.json)）已接入 `/play` 本地预览（完成 `de-slop` 精简），已通过 Flask 页面测试及本地浏览器 360px 手机端走查；`tests/` 全套 33 项用例通过。
- **技术路线已定（方案 A）**：详见[技术选型决策](docs/decisions-tech.md)与[技术架构与并行开发](docs/技术架构与并行开发.md)——沿用 Python + Flask + `sqlite3`（WAL 持久卷），部署用 `gunicorn` + `Dockerfile` 托管至 **Sealos 公有云中国大陆区**（香港轻量服务器 + 自购域名为同镜像备选），大模型用 DeepSeek（¥100 预算）。
- **防膨胀门禁已就绪**：仓库提交前钩子校验 `project_F_立场人生/` 下待提交文本/代码单文件不超过 `40 KB`。

## 随后做什么

1. **补齐第 1 轮 DeepSeek 真模型实测**：本地临时导出 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`MODEL_NAME`，用[已核高额彩礼材料](docs/首演取材_高额彩礼.md)联调两侧首票、删去关键依据的缺口与错归因拒收，把实测耗时与用量写入[验收记录](docs/验收记录.md)。[AI 生成两幕开发任务书](docs/开发任务书_AI生成两幕.md)
2. **进入第 3 轮 SQLite + Sealos 集成**：按[技术架构与并行开发](docs/技术架构与并行开发.md)推进 `sources/`（知乎在线取材）与 `app.py`（`sqlite3` WAL 持久化 + 生成消费线程 + `Dockerfile`），将 `StaticPreviewBackend` 替换为真实持久层。
3. **公网部署与端到端复验**：容器首版上线 Sealos 国内区后，实测大陆手机 4G/5G 无痕浏览器、微信内置浏览器打开情况、容器内 `zhihu-cli` 及 DeepSeek 耗时用量；若默认域名受微信拦截，按方案 B 切至香港轻量服务器 + 自购域名。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据写入[验收记录](docs/验收记录.md)，启动与测试见 [README](README.md)。
