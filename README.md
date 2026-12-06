# 逆转辩驳-看山小剧场

**知乎黑客松 S3｜AI × 知识与探索赛道** 参赛作品

![《逆转辩驳-看山小剧场》宣传主图](src/static/generated/theater/cover_capsule.png)

> 分歧总是存在的，但人们从未放弃过互相理解的尝试。用一个小剧场，去体验对方的一小段人生吧！

## 参赛资料与快速入口

| 入口 | 说明 |
| --- | --- |
| **在线体验** | <https://kanshan-ghfikrvy.sealosbja.site>（免登录、零安装；已完成桌面与 360×780 手机视口验收，大陆移动网络与微信内置浏览器待实机复验） |
| **产品说明计划书** | [产品说明计划书.md](产品说明计划书.md)（可直接复制至 S3 提报页，首屏附评委 90 秒快速体验指南、技术方案与实测数据） |
| **本地运行与部署指南** | [src/README.md](src/README.md)（本地启动、无密钥预览、71 项离线测试、GHCR 云端构建与 Sealos 国内区部署） |
| **实测验收记录** | [src/docs/验收记录.md](src/docs/验收记录.md)（DeepSeek 三档真模型联调、首演双侧 8 路径与双端浏览器走查、71/71 自动化测试） |
| **产品与架构文档** | [产品设计书](src/产品设计书.md) · [产品决策](src/docs/decisions-product.md) · [技术选型](src/docs/decisions-tech.md) · [技术架构](src/docs/技术架构与并行开发.md) |
| **项目交接与最新状态** | [HANDOFF.md](HANDOFF.md) · [src/handoff.md](src/handoff.md) |

---

## 项目简介：把知乎争议从“旁观站队”变成“亲历两幕”

知乎社区沉淀了大量关于社会、职场与家庭议题的真实一手经历，但读者带着已有立场浏览争议问题时，往往只挑符合直觉的回答看，很难真正理解对立面当事人在具体约束下为何那样权衡。

**《逆转辩驳-看山小剧场》**（核心工程目录位于 `src/`）是一款面向知乎争议话题的 **AI 两幕换位体验小剧场**。它不是又一个把观点压缩成干巴要点的“总结机器人”，也不是容易跑偏瞎编的“自由聊天角色扮演”，而是把真实知乎回答编排成一局 **“开局固定、四路分叉、逐条可回查原文”** 的短小剧场：

| 步骤 | 路由 | 读者眼前发生什么 |
| --- | --- | --- |
| **1. 剧场入场** | `/` | 浏览《逆转辩驳-看山小剧场》宣传主图与剧场导语，一键进入小剧场。 |
| **2. 带题投首票** | `/play/ballot` | 首票记录你当下更倾向的做法。默认进入**高额彩礼**首演，也可**带入一个有明确分歧的知乎问题**。首演理由留空即可开演，填写后 AI 会按你的困惑重新编排。 |
| **3. 排练候场** | `/play/waiting/<req_id>` | 首演两侧空理由标准票命中容器内置预热池，**近零等待开演**；自定义困惑或带入有明确分歧的知乎问题由后台消费线程调用 DeepSeek 编排并复核，页面以 `2.5s` 轮询显示实际已候场时间并区分排队与生成状态，刷新与双击绝不重复生成。 |
| **4. 两幕连续抉择** | `/play/game/<req_id>/act1`<br>`/play/game/<req_id>/act2` | 亮相页先展示「你的首票」再切入换位扮演的角色。首演选「既然说好会回礼退还，婚前就该按约定先凑齐」换位演男方筹款（`e1`），体验先凑彩礼会怎样占用装修款；选「凑钱要挪装修款或借债，哪怕会退还也该先重谈」换位演另一户家庭女方的第二次沟通（`e2`），体验讲清退还后仍借不到现金的难处。两幕各有两个行动，折叠依据可展开查阅。 |
| **5. 终幕回放与原文回查** | `/play/game/<req_id>/ending` | 「后续」交代本路径的结果，有未确认事项时显示「未知的幕后情况」。「首票与原问题」保留首票和填写过的理由，「你扮演『角色名』时的顾虑」回顾角色的取舍，并提供「相关知乎原文」。可从「演出回放」点击「回看后续」，在「知乎原文」逐条查阅出处或重走第一幕。 |

两条首演取自不同家庭，按当事人面对的具体决定选材。真实作者在首票题上会怎么选属于未知。[首演取材](src/docs/首演取材_高额彩礼.md)

---

## 核心特色与技术亮点

1. **首演零等待 + 陌生知乎链接在线补全文取材**
   - 首演议题[《18.8 万的彩礼真的很过分吗？》](https://www.zhihu.com/question/1905619148186317842)（及 5 篇跨家庭一手原帖 `e1`–`e5`，详见[首演取材](src/docs/首演取材_高额彩礼.md)）内置经脱敏与契约校验的预热种子（`src/sources/seeds/`），零知乎额度消耗、标准首票秒开两幕。
   - 带入一个有明确分歧的知乎问题时，服务端通过官方 `zhihu-cli` 先调 `question answers`；针对该接口真实协议仅返 `Summary`（不含正文与标题）的限制，自动最多补调 1 次 `search zhihu`，按 `answer_token` 去重合并并升级为正文节选（`original_excerpt`），结果持久化缓存至 SQLite，避免重复消耗每日开放平台额度。
2. **“开局一次性编排 + 独立复核”三层防幻觉护栏**
   - 第一层：`jsonschema`（Version 1 契约）严格校验结构完整性与字段类型。
   - 第二层：确定性领域校验（`src/generation/validators.py`），校验换位选项编号、4 条路径可达性、跨分支 `uses_change_id` 指针、禁止不同家庭混写成同一人自述、禁止纯摘要或纯设定支撑关键节点、禁止伪造片段编号。
   - 第三层：同模型**独立复核调用**（`temperature=0.0`），逐条审查角色顾虑支撑、两幕反事实实质差异、提前剧透（`premature_disclosure`）与错归因；严格区分原作者自述（`reported`）、有依据推演（`inferred`，必附 `basis`）与演练设定（`setting`）。当核心立场前提严重缺失或材料为空时，诚实输出 `insufficient_material` 并保留原问题与已有出处链接，绝不硬编剧情。
3. **DeepSeek `low` 轻思考三档实测定型**
   - 经 `enabled/high`、`disabled` 与 `low`（`reasoning_effort="low"` + `DEFAULT_MAX_TOKENS=16384`）三档真模型实测对比，`low` 档在速度、复杂 JSON 稳定性与防剧透复核间取得最佳平衡，三组基准预设（高额彩礼双侧首票 + 缺料用例）**3/3 通过**，且实测中独立复核成功拦截提前泄露 16 万回礼的候选并触发自动重写修正。
4. **非对话框 · 移动优先看山小剧场视觉**
   - 围绕知乎官方开放的**刘看山 IP** 与剧场隐喻构建视觉体系（含 8 项舞台组件、3 项切幕转场 GIF 与宣传主图），告别传统 AI 聊天气泡框。
   - `360px` 移动优先响应式排版，触控按钮 `>= 44px`，全 6 页已通过 `360×780` 与 `1280×800` 浏览器走查，零横向溢出。
5. **稳健的单容器工程底座与 71 项离线自动化测试**
   - Python 3.12 + Flask + Jinja2 + Gunicorn（`-w 1 -k gthread --threads 4`）+ SQLite WAL（PVC `/app/instance`）。
   - 支持 `submission_token` 幂等防重、在途同指纹去重、匿名会话隔离、写事务外调用模型、超时租约恢复、预热种子按新 `game_id` 无损升级与容器重启续玩；离线全套测试 **71/71 通过**。

---

## 系统架构

```mermaid
flowchart LR
    User["知乎读者 / 评委<br/>(手机 & 桌面浏览器)"] --> Web["Flask + Jinja2 剧场前端<br/>(src/app.py · src/player_web/)"]
    Web --> Sources["知乎取材与快照缓存<br/>(src/sources/)"]
    Sources -->|首演议题| Curated["已核首演快照 e1-e5<br/>+ 预热种子 sources/seeds/"]
    Sources -->|陌生知乎链接| ZhihuCLI["zhihu-cli<br/>question answers + search zhihu"]
    Web --> DB["SQLite WAL 持久层<br/>(src/storage/ · PVC /app/instance)"]
    DB --> Worker["单后台消费线程<br/>(租约领取 · 写锁外调模型)"]
    Worker --> Pipeline["DeepSeek 生成 + 独立复核管线<br/>(src/generation/)"]
    Pipeline --> Gate["三层校验护栏<br/>Schema · 领域树 · 独立复核"]
    Gate -->|ready / insufficient_material / error| DB
```

| 层级 | 技术选型 | 选型理由 |
| --- | --- | --- |
| Web 与页面 | Python 3.12（本地兼容 3.9）、Flask 3.1.3、Jinja2、手写移动优先 CSS | 零前端构建复杂度、首屏加载快、天然适配国内手机与微信内置浏览器 |
| 生产运行器 | Gunicorn（`-w 1 -k gthread --threads 4`） | 保证单容器内唯一后台消费线程并稳定并发服务页面请求 |
| 数据持久化 | SQLite3（WAL 模式 + 短连接）+ PVC `/app/instance` | 零外部数据库运维负担，容器重启不丢已固定剧本与快照缓存 |
| AI 生成与校验 | OpenAI Python SDK → DeepSeek（`deepseek-flash`，`DEEPSEEK_THINKING=low`）+ `jsonschema` + 领域/复核校验 | 国内直连稳定、单局成本低（约 ¥0.03–0.05/局），结构化输出可控 |
| 知乎能力接入 | 官方 `zhihu-cli`（容器构建阶段 SHA-256 校验安装至 `/usr/local/bin/zhihu-cli`） | 复用官方鉴权与协议封装，配合 SQLite 缓存严控每日调用额度 |
| 构建与部署 | Dockerfile + GitHub Actions → GHCR → Sealos 国内区（香港轻量服务器方案 B 兜底） | 零本地 Docker 即可云端构建 `linux/amd64` 镜像，国内区 HTTPS 直连 |

---

## 快速开始

### 1. 本地运行（含真模型或无密钥预览）

```bash
cd src

# 安装依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 方式 A：零密钥本地预览界面与全部小剧场动效
PREVIEW_MODE=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python app.py

# 方式 B：完整模式（SQLite WAL + 内置首演预热种子 + DeepSeek 实时生成）
export OPENAI_BASE_URL="https://api.deepseek.com"
export MODEL_NAME="deepseek-flash"
export DEEPSEEK_THINKING="low"
export OPENAI_API_KEY="<你的 DeepSeek 密钥>"
export DB_PATH="instance/standpoint.db"
export PREWARM_SEEDS_DIR="sources/seeds"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python app.py
```

启动后访问 <http://127.0.0.1:8000/>（健康检查：`/healthz`，美工素材槽位核验页：`/play/preview/theater-slots`）。

### 2. 运行离线自动化测试（71 项，零外网与额度消耗）

```bash
cd src
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:capture -p no:cacheprovider
```

### 3. 云端镜像构建与 Sealos 公网部署

本机无需安装 Docker：推送 `main` 后 [.github/workflows/build-standpoint-image.yml](.github/workflows/build-standpoint-image.yml) 会自动构建并推送 `ghcr.io/yzpeng-tcmp/standpoint-life:latest`。在 GitHub Packages 将该镜像设为 **Public** 后，按 [src/README.md](src/README.md#云端镜像构建与-sealos-国内区部署方案-a--零本地-docker) 在 Sealos 应用管理挂载 `/app/instance` PVC、配置环境变量即可公网 HTTPS 上线。

---

## 仓库结构

```text
kanshan-theater/
├── README.md                                  # 项目总览（本文件）
├── 产品说明计划书.md                            # 知乎黑客松 S3 参赛产品说明计划书（Markdown）
├── HANDOFF.md                                 # 仓库级项目交接与最新状态
├── .github/workflows/build-standpoint-image.yml # GHCR 零本地 Docker 自动构建工作流
├── tools/zhihu-cli.sh                         # 本地 Mac 调用知乎开放平台 CLI 的安全包装器
├── zhihu-cli-skill/                           # 官方知乎 CLI Skill 参考文档与脚本
└── src/                                       # 核心应用代码与文档
    ├── app.py                                 # Flask 主入口、SQLite WAL 与后台消费线程装配
    ├── sources/                               # 知乎取材、search 补全文、缓存与首演预热种子 sources/seeds/
    ├── storage/                               # SQLite WAL 持久层、防重登记、租约恢复与预热导入
    ├── generation/                            # Version 1 Schema、领域与独立复核校验、DeepSeek 客户端
    ├── player_web/                            # 视图组装、剧场素材槽位解析、Flask 蓝图与预览后端
    ├── templates/ & static/                   # 360px 移动优先小剧场页面、幕布动效与 11 项美术素材
    ├── scripts/install_zhihu_cli.sh           # 容器构建期安装官方 zhihu-cli（SHA-256 校验）
    ├── Dockerfile                             # Python 3.12 + Gunicorn + zhihu-cli 生产镜像
    ├── tests/                                 # 71 项离线单元与端到端集成测试
    └── docs/                                  # 产品/技术决策、架构分工、首演取材与验收记录
```

---

## 合规、安全与版权声明

- **密钥安全**：`OPENAI_API_KEY`、`ZHIHU_ACCESS_SECRET`、`SECRET_KEY` 等敏感配置全部通过服务端运行环境变量注入，绝不写入源码、前端响应、日志或 Git 仓库。
- **内容边界与原文归属**：所有引用的知乎原问题与回答均保留原作者署名与原始链接，页面标明「当事人自述」「有依据推演」「演练设定」，并列出「未知的幕后情况」；本作品仅提供换位理解练习，不构成对任何真实事件的事实裁决。
- **IP 使用声明**：作品中融入的知乎官方「刘看山」形象素材严格遵循知乎黑客松 S3 赛事规范，仅用于本次比赛期间的展示与非商业用途；赛后如需商业使用将另行联系知乎取得正式授权。
