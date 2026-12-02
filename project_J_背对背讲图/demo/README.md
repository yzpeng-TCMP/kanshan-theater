# 背对背讲图 · Demo

一个可以独自试讲的单页：讲者看得到目标图、写下自己的讲稿；搭档只听到文字，
复述「我听到了什么」，保留所有仍然成立的候选图，并指出支持或排除它的周次。
补一句能区分两图的关系后，候选收敛到一张；改稿说错时，页面给出零匹配反证。

题目为团队自制的三套双折线练习数据，未使用真实班级成绩。

## 快速启动

```bash
cd project_J_背对背讲图/demo
python3 app.py --port 8787 --debug
# 打开 http://127.0.0.1:8787
```

- 同一 Wi-Fi 下用手机体验：`python3 app.py --host 0.0.0.0 --port 8787`，
  手机访问 `http://<电脑局域网 IP>:8787`（启动日志会打印）。
- 需要 Python 3.9+，无第三方依赖。
- `--debug` 才开放 `/api/_debug/*`（隔离验收用；演示不需要）。

### 接入在线模型（可选）

不配置时页面使用**本地规则（离线兜底）**，功能完整；配置后默认走在线模型：

```bash
export ZJ_MODEL_BASE_URL="https://api.deepseek.com/v1"   # 任意 OpenAI 兼容 /chat/completions
export ZJ_MODEL_NAME="deepseek-chat"
export ZJ_MODEL_API_KEY="sk-..."
python3 app.py --port 8787 --debug
```

- 密钥只在服务端环境变量，不下发前端、不写入代码。
- 模型超时/不可用会自动退回本地规则，页面显示黄色兜底提示。
- 也可在页面顶部切「手动选关系」，完全不依赖模型。

## 怎么玩（90 秒）

1. 选一套题（或直接开始），左侧看到你自己的目标图，写一两句你会怎么向同学讲这张图。
2. 点「交给搭档」：右侧显示搭档听到的关系、还留下的候选（甲/乙）、以及每条的周次读数。
3. 若还留两张，搭档会追问一句；点标准句或自己补一句回答，再收一次结果（每局一次）。
4. 可随时改稿重算。点「揭晓目标」看搭档是否锁定了你的图、测试第 1 步到第 2 步是哪句话改变了判断。
5. 「重开一轮」会换目标与候选顺序；页面底部「90 秒演示」提供固定目标的评委脚本
   （一句共有走势 → 补一句区分 → 改成矛盾句）。

## 复验命令

```bash
cd project_J_背对背讲图/demo

# 1) 引擎 + 接口测试（独立进程起服务，随机端口）
python3 -m unittest discover -s tests -v

# 2) 模型 6 用例（有 Key 才实测；无 Key 输出 skipped_no_model + 本地规则基线）
python3 eval/run_eval.py

# 3) 隔离验收：四组请求正文逐字相同 + 结果对照（需 --debug + ZJ_MODEL_FAKE=1）
python3 eval/isolation_check.py

# 4) 手工跑通 90 秒流程，见 docs/ACCEPTANCE.md
```

截图证据在 `docs/evidence/`，当前测试与模型结果见 `eval/README.md`。

## 目录

```
app.py            标准库 HTTP 服务：会话、随机目标/顺序、三种抽取模式、揭晓
engine.py         12 种关系事实、本地规则抽取、筛选、周次证据、追问
model_client.py   OpenAI 兼容模型客户端 + 请求正文留痕（隔离验收）
data/charts.json  三套自制题（每套 2 张候选图）
web/              单页前端（原生 HTML/CSS/JS，内联 SVG 图表）
tests/            独立验收测试（unittest）
eval/             模型 6 用例与隔离报告
docs/CONTRACT.md  接口与交互契约
docs/ACCEPTANCE.md 90 秒验收单与实测记录
```

## 已知边界

- 当前只做本机/局域网；公网部署与手机真机/移动网络验收未完成（390px 仅浏览器尺寸模拟，无横向溢出）。
- 在线模型未实测（本机无 Key），`eval/model_report.json` 明确 `verified:false`。
- 本地规则只覆盖固定关系词典，留出集基线 4/6；超出范围会显示「这句话还无法判断」，建议改稿或切手动模式。
- 刷新页面即新开一局，讲稿不持久化；一局一次追问、改稿不限次数。
- 90 秒验收只做过开发侧脚本化复跑（见 `docs/ACCEPTANCE.md`），尚无真人计时。
