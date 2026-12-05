# 立场人生 · 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位本轮任务。

更新于 2026 年 12 月 6 日。参赛赛道为 AI × 知识与探索。生成版已完成两幕生成模块、玩家网页壳及「模拟小剧场」全套 11 个美术素材，等待接入在线取材与 SQLite 持久化集成。

## 当前状态

- **已完成瘦身清理**：旧版 v3.0 权重设计及社团投诉旧 Demo（`engine.py`、`ai.py`、`cases/club_report.json`、旧业务模板及旧测试）已移除，摘要归档于[旧版归档摘要](docs/old_version.md)（完整代码在提交 `ee9b3a2`）。
- **底座与生成/界面模块可运行**：保留 [app.py](app.py)（`/` 与 `/healthz`）、[templates/base.html](templates/base.html) 与 [static/style.css](static/style.css)；已完成 `generation/` 两幕生成与校验模块、`player_web/` + `templates/generated/` 小剧场界面，测试套 `tests/` 共 33 项用例通过。
- **小剧场美术素材已交付（11/11 就绪）**：`static/generated/theater/stage/`（8 张静态舞台与幕布 PNG）与 `static/generated/theater/transitions/`（3 个 `480×360` 切幕转场 GIF，单文件 `442–794 KB`、`1400 ms`）已全部接入并通过桌面端 `1280×800` 及移动端 `360×780` 浏览器实测；同步修正 `static/generated/theater.css` 中 `[hidden]` 占位元素优先级。
- **技术路线已定（方案 A）**：详见[技术选型决策](docs/decisions-tech.md)与[技术架构与并行开发](docs/技术架构与并行开发.md)——沿用 Python + Flask + `sqlite3`（WAL 持久卷），部署用 `gunicorn` + `Dockerfile` 托管至 **Sealos 公有云中国大陆区**（香港轻量服务器 + 自购域名为同镜像备选），大模型用 DeepSeek（¥100 预算）。
- **防膨胀门禁已就绪**：仓库提交前钩子校验 `project_F_立场人生/` 下待提交文本/代码单文件不超过 `40 KB`。

## 随后做什么

1. 按[技术架构与并行开发](docs/技术架构与并行开发.md)完成 `sources/`（知乎取材）与 `app.py`（`sqlite3` WAL 持久化 + 消费线程 + `Dockerfile`）集成，替换当前预览态 `StaticPreviewBackend`。
2. 两幕生成先用两侧首票和[已核高额彩礼材料](docs/首演取材_高额彩礼.md)联调 DeepSeek，验证每局四条路径、删去关键依据后的缺口提示及错归因拒收。[AI 生成两幕开发任务书](docs/开发任务书_AI生成两幕.md)
3. 容器首版上线 Sealos 国内区后，实测大陆手机 4G/5G 无痕浏览器、微信内置浏览器打开情况、容器内 `zhihu-cli` 及 DeepSeek 耗时用量；若默认域名受微信拦截，按方案 B 切至香港轻量服务器 + 自购域名。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据写入[验收记录](docs/验收记录.md)，启动与测试见 [README](README.md)。
