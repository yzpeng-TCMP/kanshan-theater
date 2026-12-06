# 逆转辩驳-看山小剧场（原立场人生）· 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位当前状态与后续任务。

更新于 2026 年 12 月 7 日。参赛赛道为 AI × 知识与探索，统一对外品牌名为 **《逆转辩驳-看山小剧场》**（工程目录 `src/`，容器镜像名保留 `standpoint-life`）。本轮已完成赛前体验复验检出的首演资金逻辑与剧透修复、「先重新谈」女方 `e2` 路线升级、手机第一幕首屏前移、终幕顾虑旁原文直达及三处入口提示修正，离线全套测试 **71/71 通过**，并已完成本地双端浏览器（`360×780` / `1280×800`）实测与旧库无损升级验证。

## 当前状态与已验证项

- **首演双侧差异化预热与无损升级（[sources/seeds/](sources/seeds/debut_pay_first.json)）**：
  - 「婚前先给足」（`debut_pay_first.json`，新 `game_id`: `game_debut_pay_v2_9a33`）：保留男方筹款 `e1` 路线，修正「先不动装修款 → 保留装修款，尝试另筹 8.8 万元彩礼差额」的资金与未知逻辑，另一条挪用装修款分支保留 8.8 万元装修缺口并于终幕揭晓 16 万元回礼与装修如期。
  - 「先重新谈金额和安排」（`debut_renegotiate.json`，新 `game_id`: `game_debut_talk_e2_v2`）：升级为已核验的 `e2` 女方第二次沟通现场，明确标注同主题下另一户家庭，保留 58.8 万 / 8.8 万元原金额、作者与出处链接，区分父亲提数（不编造动机）、女方说过的话与演练推演，第一幕零剧透，四结局全部可达。
  - `storage/repository.py` 复用排序更新为 `ORDER BY is_seed DESC, created_at DESC, rowid DESC`，含旧 `game_id` 种子与旧局的测试 SQLite 升级验证通过：新会话命中新版、旧局仍可续玩。
- **手机端首屏行动前移与终幕原文直达（[act1.html](templates/generated/act1.html) / [ending.html](templates/generated/ending.html)）**：
  - 第一幕重构为「我是谁 → 眼下发生了什么 → 我怎么选」，依据去重后默认折叠可展开并醒目保留「当事人自述 / 有依据推演 / 演练设定」标签；`360×780` 视口下路径 A 首个行动按钮从 `~2055 px` 前移至 **`844 px`**（路径 B **`1021 px`**），滚动一次完整可见；`1280×800` 下为 `742 px / 791 px`。
  - 终幕在核心顾虑暖金卡旁提前放出本路径最相关的知乎原回答直达卡（多来源路径按实际引用权重匹配），保留完整「演出回放」与「知乎原文出处」。
- **入口提示与防回归加固（[ballot.html](templates/generated/ballot.html) / [waiting.html](templates/generated/waiting.html) / [theater.js](static/generated/theater.js) / [prompts.py](generation/prompts.py)）**：
  - 首票理由框仅在有预热首演时明确提示「首演理由留空即可开演；填写后，AI 会按你的困惑重新编排」；
  - 候场页模板与 `theater.js` 均去掉固定「预计约 30 秒／大约半分钟」，保留实际已等时间，并按可靠状态区分 `queued`（排队候场中）与 `running`（AI 正在生成后续剧目）；
  - 首页、带题页与参赛材料统一改为「带入一个有明确分歧的知乎问题」；`prompts.py` 补充禁止面向玩家文案输出内部编号与禁止在 `claims[].basis` 提前剧透规则。
- **离线与本地实测**：`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:capture -p no:cacheprovider` **71 passed in 1.77s**；双种子契约校验 `0` 误差；`360×780` 与 `1280×800` 本地真实 SQLite 服务实机走查零横向溢出、零控制台报错、零失败请求；全仓库受检文本/代码文件 `< 40 KB`（详见[验收记录](docs/验收记录.md#赛前首演修复女方-e2-升级与手机首屏验收2026-12-07)）。

## 当前线上版本与下一步待办

1. **推送并滚动更新线上服务（保留 `/app/instance` PVC）**：当前公网 <https://kanshan-ghfikrvy.sealosbja.site>（Sealos 北京区 `kanshan-theater-jtafqvpa`）仍运行此前版本（`origin/main` 在 `5d4eb15`）。负责人执行 `git push origin main` 触发 GHCR 镜像构建，待镜像就绪后在 Sealos 滚动更新（务必保留 2 GiB PVC `/app/instance`），随后在公网开新局验证两侧首演命中新版（男方修正版 + 女方 `e2` 版）且旧局不受影响。
2. **大陆实机复验与三人手机试玩**：在公网更新后，用大陆手机 4G/5G 无痕浏览器与微信内置浏览器实测可达性（若微信拦截默认域名，按同镜像方案 B 切换香港轻量服务器 + 独立域名）；安排 3 位首次玩家用手机独立玩完一局并记录实际完局人数、回答与获准引用的匿名原话（与工程验收分列）。
3. **赛前正式提报**：北京时间 2026 年 12 月 7 日 10:00 前完成 [S3 官方指南](https://hackathon-s3.event.zhihu.com/) 作品提报（附公网链接、[产品说明计划书](../产品说明计划书.md)、公开仓库及可选演示视频）。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据见[验收记录](docs/验收记录.md)，启动与测试见 [README](README.md)。
