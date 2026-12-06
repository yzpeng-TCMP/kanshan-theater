# 逆转辩驳-看山小剧场（原立场人生）· 项目交接

从仓库根目录接手本项目时，先读[项目开发约定](AGENTS.md)，再按下文定位当前状态与后续任务。

更新于 2026 年 12 月 7 日。参赛赛道为 AI × 知识与探索，对外品牌名为 **《逆转辩驳-看山小剧场》**（工程目录 `src/`，容器镜像名为 `standpoint-life`）。本轮根据试玩反馈合并第一幕的重复文案，改为三条第二人称「你的处境」。离线全套测试 **76/76 通过**，涉及新种子、已有会话续玩与终幕回放。

## 当前状态与已验证项

- **首演双侧差异化预热与无损升级（[sources/seeds/](sources/seeds/debut_pay_first.json)）**：
  - 「婚前先给足」（`debut_pay_first.json`，`game_debut_pay_v3_9a33`）是男方 `e1` 筹款路线，第一幕交代订婚在即、装修款和彩礼差额、和伴侣说过的打算、回礼金额未知以及重谈的顾虑。
  - 「先重新谈金额和安排」（`debut_renegotiate.json`，`game_debut_talk_e2_v3`）是另一户家庭的女方 `e2` 路线，第一幕交代父亲提出 58.8 万元、女方说明退还及另给 8.8 万元的安排、第二次会面仍借不到钱的僵局。
  - 旧 SQLite 测试库导入新版后，新会话命中新种子，旧会话仍能续玩。旧剧本的纯文字处境和折叠顾虑仍可读。
- **第一幕版式与出处（[act1.html](templates/generated/act1.html) / [ending.html](templates/generated/ending.html)）**。女方亮相标题显示「第二次与男方家沟通彩礼安排的女方」，「另一户家庭」的取材说明可在依据里查看。角色亮相后进入「你的处境」，再选行动。依据去重折叠并保留「当事人自述 / 有依据推演 / 演练设定」标签。终幕回放同步显示已读到的要点，核心顾虑旁可点回对应知乎原文。
- **入口提示与防回归加固（[ballot.html](templates/generated/ballot.html) / [waiting.html](templates/generated/waiting.html) / [theater.js](static/generated/theater.js) / [prompts.py](generation/prompts.py)）**：
  - 首票理由框仅在有预热首演时明确提示「首演理由留空即可开演；填写后，AI 会按你的困惑重新编排」；
  - 候场页模板与 `theater.js` 均去掉固定「预计约 30 秒／大约半分钟」，保留实际已等时间，并按可靠状态区分 `queued`（排队候场中）与 `running`（AI 正在生成后续剧目）；
  - 首页、带题页与参赛材料统一改为「带入一个有明确分歧的知乎问题」；`prompts.py` 补充禁止面向玩家文案输出内部编号与禁止在 `claims[].basis` 提前剧透规则。
- **离线验收**。`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:capture -p no:cacheprovider` **76 passed**，双种子均通过 `generation --validate-output` 契约和领域校验。[验收记录](docs/验收记录.md)
- **本地浏览器验收**。用独立 SQLite WAL 库从首页走完双侧首演八条路径，核对手机 `360×780` 与桌面 `1280×800` 的要点、依据与终幕原文。手机首个行动距页面顶部为 `695 / 748 px`（男方 / 女方，女方为标题调整后复验值）。旧版种子也在新服务走通。浏览器只报了旧版可复现的 `/favicon.ico` 404。[验收记录](docs/验收记录.md)

## 当前线上版本与下一步待办

1. **推送并滚动更新线上服务（保留 `/app/instance` PVC）**。女方标题调整仅在本地，本地 `origin/main` 跟踪引用为 `f66c8d6`。负责人执行 `git push origin main` 触发 GHCR 构建，在 Sealos 北京区实例 `kanshan-theater-jtafqvpa` 滚动更新并保留 2 GiB PVC，随后从公网开新局复验两侧「你的处境」与旧局续玩。预留北京时间 **09:00 至 10:00** 做公网复验和提报。[公网入口](https://kanshan-ghfikrvy.sealosbja.site)
2. **大陆实机复验与三人手机试玩**：在公网更新后，用大陆手机 4G/5G 无痕浏览器与微信内置浏览器实测可达性（若微信拦截默认域名，按同镜像方案 B 切换香港轻量服务器 + 独立域名）；安排 3 位首次玩家用手机独立玩完一局并记录实际完局人数、回答与获准引用的匿名原话（与工程验收分列）。
3. **赛前正式提报**：北京时间 2026 年 12 月 7 日 10:00 前完成 [S3 官方指南](https://hackathon-s3.event.zhihu.com/) 作品提报（附公网链接、[产品说明计划书](../产品说明计划书.md)、公开仓库及可选演示视频）。

产品取舍查[产品设计书](产品设计书.md)与[产品决策](docs/decisions-product.md)，实测证据见[验收记录](docs/验收记录.md)，启动与测试见 [README](README.md)。
