# 逆转辩驳-看山小剧场（原立场人生）· 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位本轮任务。

更新于 2026 年 12 月 7 日。参赛赛道为 AI × 知识与探索，已统一对外品牌名为 **《逆转辩驳-看山小剧场》**（工程目录已规范重命名为 `src/`，镜像名仍保留 `standpoint-life` 以免改 Sealos 镜像名）。第 1–4 轮开发、玩家视角 UI 打磨与上线前 3 项收口已全部完成（两幕生成校验 + 小剧场前端 + SQLite WAL 持久层与后台消费 + 陌生知乎链接 `question answers` + `search zhihu` 补全文修复 + 预置首演种子内置容器 + GitHub Actions 零本地 Docker 自动构建 GHCR 镜像），离线全套测试 **70/70 通过**；下一步推送 GitHub 触发云端镜像构建并在 Sealos 国内区拉取部署与公网实测。

## 当前状态

- **已完成瘦身清理**：旧版 v3.0 权重设计及社团投诉旧 Demo（`engine.py`、`ai.py`、`cases/club_report.json`、旧业务模板及旧测试）已移除，摘要归档于[旧版归档摘要](docs/old_version.md)（完整代码在提交 `ee9b3a2`）。
- **第 1 轮两幕生成模块已封板（真模型实测 3/3 通过）**：已完成 [generation/](generation/__init__.py)（Version 1 Schema、领域/复核校验、DeepSeek OpenAI 兼容客户端、CLI 联调入口）；DeepSeek 默认参数定型为 `DEFAULT_MAX_TOKENS=16384` + `DEEPSEEK_THINKING=low`（`reasoning_effort="low"`），`high-bride-price-pay`（`ready`）、`high-bride-price-talk`（`ready`，32.5s）、`gap-example-01`（`insufficient_material`，17.6s）3/3 通过，详见[验收记录](docs/验收记录.md)。
- **第 2 轮小剧场玩家网页与玩家视角 UI 打磨已完成**：[player_web/](player_web/__init__.py)、[templates/index.html](templates/index.html)、[templates/generated/](templates/generated/ballot.html)、[static/generated/](static/generated/theater.js)（含[模拟小剧场 8 张舞台图、3 个切幕 GIF](static/generated/theater/manifest.json)与首页宣传主图 [cover_capsule.png](static/generated/theater/cover_capsule.png)）已完成首页小剧场化与醒目主按钮、带题页问题高亮与首票行动提示、排练候场精简提示（「演员排练中，请稍等……」与 `2.5s` 自动轮询）、第一/二幕角色扮演与小剧场口吻抉择提示、终幕未交代幕后细节文案、放大高亮对方顾虑总结及「演出回放」线性小人箭头路径设计，全部 6 个界面通过 `1280×800` 与 `360×780` 浏览器实测。
- **第 3–4 轮全栈集成与上线前 3 项收口已完成（离线验收 70/70 全绿）**：
  - **知乎取材与真实协议修复 [sources/](sources/__init__.py)**：首演高额彩礼走已核 `curated` 快照（`e1`–`e5`，零知乎额度）；针对知乎 `question answers` 真实协议仅返 `Summary`（不含 `Title`/`AuthorName`/`ContentText`）的 P0 阻断缺陷，新增 `ZhihuCLIAdapter.search_zhihu`（`zhihu-cli search zhihu --query <q> --count <n>`），`load_question_url` 未命中 SQLite 缓存时先调 `question answers`，若缺 `original_excerpt` 或缺标题则最多补调 1 次 `search zhihu`（优先用用户填写标题，其次首条摘要前 30 字，空结果退回问题链接），按 `answer_token`/URL 去重升级同题与高相关正文节选并补全标题，仍无正文时如实保留摘要供下游走 `insufficient_material`；[ballot.html](templates/generated/ballot.html) 同步优化“问题标题”填写引导。
  - **SQLite WAL 持久化、预置首演种子与容器化 [storage/](storage/__init__.py) / [sources/seeds/](sources/seeds/debut_pay_first.json)**：默认库 `instance/standpoint.db`（WAL + 短连接 + 幂等防重 + 双会话隔离 + 租约恢复 + 进程重启续玩）；已完成脱敏清洗与契约复核的 [debut_pay_first.json](sources/seeds/debut_pay_first.json)（`筹办婚事的男方`）与 [debut_renegotiate.json](sources/seeds/debut_renegotiate.json)（`婚前筹款男方`，已清除原 `household-male-1` 内部编号），并在 [Dockerfile](Dockerfile) 默认设置 `ENV PREWARM_SEEDS_DIR=/app/sources/seeds`，空库启动即可让首演两侧空理由标准票零等待开场。
  - **零本地 Docker 云端镜像构建**：仓库根目录新增 [build-standpoint-image.yml](../.github/workflows/build-standpoint-image.yml)（`main` 路径过滤与手动触发，使用内置 `GITHUB_TOKEN` 构建 `linux/amd64` 镜像并推送 `ghcr.io/<owner_lc>/standpoint-life:latest` 与 `sha-<短哈希>`），[README.md](README.md) 已改为首选 GHCR → Sealos 部署清单。
  - **本轮实测**：`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -v -p no:capture -p no:cacheprovider` **70 passed in 1.07s**；Ruby YAML 解析器核验工作流语法通过；两份预置种子均通过 `validate_output_contract` 且单文件约 `9–11 KB`（全项目待提交文本/代码文件均 `< 40 KB`）。
- **防膨胀门禁已就绪**：仓库提交前钩子校验 `src/` 下待提交文本/代码单文件不超过 `40 KB`。

## 随后做什么

1. **确认 GHCR 镜像构建并设为 Public**：在 GitHub Actions 检查 `Build and Push Standpoint Life Image` 构建通过，并在 GitHub Packages 将 `standpoint-life` 设为 Public（或在 Sealos 填镜像凭证）。
2. **部署至 Sealos 公有云中国大陆区（方案 A）并公网验收**：按 [README.md](README.md) 填入 `ghcr.io/yzpeng-tcmp/standpoint-life:latest`（副本数 `1`、挂载 `/app/instance` PVC、后台填齐 `SECRET_KEY` / `OPENAI_API_KEY` / `ZHIHU_ACCESS_SECRET` 等环境变量），实测 `/healthz`、首演两侧零等待开场、粘贴陌生知乎链接实测（含 `question answers` + `search zhihu` 联机）、以及大陆手机 4G/5G 无痕浏览器与微信内置浏览器可达性；若默认域名受微信拦截，按[技术选型决策](docs/decisions-tech.md)方案 B 切至香港轻量服务器 + 自购域名。
3. **回填公网链接并完成 S3 提报（12 月 7 日 10:00 截止）**：将公网 HTTPS 链接填入 [根目录 README](../README.md) 与 [产品说明计划书](../产品说明计划书.md) 并推送远端；在官方提报页提交公网链接、复制计划书 Markdown、附公开 GitHub 仓库链接及可选 60–90 秒演示视频，知乎登录回调地址留空即可（免登录版）。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据写入[验收记录](docs/验收记录.md)，参赛计划书见[产品说明计划书](../产品说明计划书.md)，启动与测试见 [README](README.md)。
