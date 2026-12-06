# 立场人生 · 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位本轮任务。

更新于 2026 年 12 月 6 日。参赛赛道为 AI × 知识与探索。第 1 轮两幕生成校验模块、第 2 轮小剧场玩家网页与第 3 轮全栈集成（知乎取材 `sources/` + SQLite WAL 持久化与单进程后台消费线程 `storage/` + 真实 `SQLitePlayerBackend` 接通 `app.py` + Sealos 容器化 `Dockerfile`）均已完成并通过离线端到端验收；下一步直接构建镜像并上线 Sealos 国内区做公网实测。

## 当前状态

- **已完成瘦身清理**：旧版 v3.0 权重设计及社团投诉旧 Demo（`engine.py`、`ai.py`、`cases/club_report.json`、旧业务模板及旧测试）已移除，摘要归档于[旧版归档摘要](docs/old_version.md)（完整代码在提交 `ee9b3a2`）。
- **第 1 轮两幕生成模块已封板（真模型实测 3/3 通过）**：已完成 [generation/](generation/__init__.py)（Version 1 Schema、领域/复核校验、DeepSeek OpenAI 兼容客户端、CLI 联调入口）；DeepSeek 默认参数定型为 `DEFAULT_MAX_TOKENS=16384` + `DEEPSEEK_THINKING=low`（`reasoning_effort="low"`），`high-bride-price-pay`（`ready`）、`high-bride-price-talk`（`ready`，32.5s）、`gap-example-01`（`insufficient_material`，17.6s）3/3 通过，详见[验收记录](docs/验收记录.md)。
- **第 2 轮小剧场玩家网页与玩家视角 UI 打磨已完成**：[player_web/](player_web/__init__.py)、[templates/index.html](templates/index.html)、[templates/generated/](templates/generated/ballot.html)、[static/generated/](static/generated/theater.js)（含[模拟小剧场 8 张舞台图、3 个切幕 GIF](static/generated/theater/manifest.json)与首页宣传主图 [cover_capsule.png](static/generated/theater/cover_capsule.png)）已完成首页小剧场化与醒目主按钮、带题页问题高亮与首票行动提示、排练候场精简提示（「演员排练中，请稍等……」与 `2.5s` 自动轮询）、第一/二幕角色扮演与小剧场口吻抉择提示、终幕未交代幕后细节文案、放大高亮对方顾虑总结及「演出回放」线性小人箭头路径设计，全部 6 个界面通过 `1280×800` 与 `360×780` 浏览器实测。
- **第 3 轮全栈集成与容器封装已完成（离线验收 65/65 全绿）**：
  - **知乎取材 [sources/](sources/__init__.py)**：首演高额彩礼走已核 `curated` 快照（`e1`–`e5`，零知乎额度）；带题页新增「带入其他知乎问题」表单，规范化链接后优先走本地 `../tools/zhihu-cli.sh` 或容器 `ZHIHU_CLI_BIN` / `zhihu-cli`，同题快照落盘 SQLite 缓存避免重复扣额度，并严格区分上游故障（`502` 可重试）与取材成功但无正文（进入 `insufficient_material` 缺口流）。
  - **SQLite WAL 持久化与单后台消费者 [storage/](storage/__init__.py)**：默认库路径 `instance/standpoint.db`，启动配置 `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;` 与每线程短连接（`timeout=20.0`）；实现 `submission_token` 幂等防重与 `409` 冲突拦截、在途同指纹复用、租约超时恢复与旧批次写入拦截、匿名 Cookie 会话隔离、进程重启后 `player_progress` 续玩，以及首演空理由标准票复用 `fixed_games` 零等待开场（支持 `python -m storage.seed` 或 `PREWARM_SEEDS_DIR` 导入已验证种子）。
  - **主入口与容器封装**：[app.py](app.py) 默认装配 `SQLitePlayerBackend`（`is_preview=False`）与唯一后台消费者线程（含 Flask reloader 防重护栏），`/healthz` 返回 SQLite WAL 与消费线程健康态（仍保留 `PREVIEW_MODE=1` 试看模式）；新增 [Dockerfile](Dockerfile)（`python:3.12-slim` + 架构自适配 SHA-256 校验安装脚本 [install_zhihu_cli.sh](scripts/install_zhihu_cli.sh) + `gunicorn -w 1 -k gthread --threads 4` + `/app/instance` 持久卷），同步更新 [.env.example](.env.example) 与 [README.md](README.md)。
  - **本轮实测**：`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -v -p no:capture -p no:cacheprovider` **65 passed in 0.98s**；真实模块导入冒烟返回 `/healthz 200`（`mode="sqlite-wal"`, `journal_mode="wal"`, `worker_running=True`）；`sh -n scripts/install_zhihu_cli.sh` 通过，所有受检文本/代码文件均 `< 40 KB`。
- **防膨胀门禁已就绪**：仓库提交前钩子校验 `project_F_立场人生/` 下待提交文本/代码单文件不超过 `40 KB`。

## 随后做什么

1. **本地实机联调与首演预热入库（可选但强烈建议）**：在本地终端临时导出 `OPENAI_API_KEY` 启动 `app.py`，可先运行 `.venv/bin/python -m storage.seed --file instance/low_pay.json` 与 `low_talk.json` 验一遍首演零等待开场与浏览器真实轮询跳转，再粘贴一条陌生知乎链接验证真实取材闭环。
2. **构建镜像并部署至 Sealos 公有云中国大陆区（方案 A）**：按 [README.md](README.md) 构建 `Dockerfile`（单副本、挂载 `/app/instance` PVC、在后台配置 `SECRET_KEY` / `OPENAI_API_KEY` / `ZHIHU_ACCESS_SECRET` 等环境变量），验证 `/healthz`、容器内 `zhihu-cli`、大陆手机 4G/5G 无痕浏览器与微信内置浏览器完整体验；若默认域名受微信拦截，按[技术选型决策](docs/decisions-tech.md)方案 B 切至香港轻量服务器 + 自购域名。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据写入[验收记录](docs/验收记录.md)，启动与测试见 [README](README.md)。
