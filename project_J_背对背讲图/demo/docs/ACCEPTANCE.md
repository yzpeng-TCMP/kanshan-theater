# 90 秒验收单（本地版）

对应 [`../project_handoff.md`](../../project_handoff.md) 的「90 秒公网验收」表。**当前记录的是
本机/局域网版本**；公网部署后把 URL 换成公网链接、用手机移动网络再跑一遍。

## 环境

```bash
cd project_J_背对背讲图/demo
python3 app.py --port 8787 --debug
```

- 2026-12-02 实测环境：macOS，Python 3.9.19，Chrome 158（headless / CDP 模拟尺寸）。
- 浏览器：Chrome/Safari 最新版；无需登录。本机/同 Wi-Fi 手机访问均未接公网。
- 「干净页面」= 新开标签页（若刷新，会自动新开一局）。

## 六步操作与实测结果

| 时间 | 评委动作 | 页面应显示 | 对应实现 | 本次实测 |
| --- | --- | --- | --- | --- |
| 0–15s | 从链接进入，无需登录；任选/直接开始一局，记下目标图 | 左栏有目标图，右栏空状态；页面不出现目标标签 | `POST /api/round`；目标身份只在 `/api/reveal` 出现 | ✅ 首屏加载 34ms（DOMContentLoaded），左栏目标图正常，右栏「搭档在另一侧」 |
| 15–35s | 用一句两张图共有的走势描述目标 | 「我听到的是」列出关系；两张候选都留下；出现搭档追问 | `status=ambiguous` + `ask` | ✅ 输入「两组每周都比上周多做了题。」→ 还留下 2 张 + 追问「A 组第一次超过 B 组是在第几周？」 |
| 35–60s | 补一句能区分两图的时间关系，先揭晓目标再对照 | 只剩一张；证据标出周次与读数；揭晓与目标一致 | `status=unique`；`/api/reveal` → `unique_target` | ✅ 点追问选项「第 3 周」→ 只剩 1 张；揭晓为乙「晚反超」，判定「锁定成功」；历史两步可查 |
| 60–80s | 把整段改成两张都不成立的一句 | 零张；指出冲突与冲突周次；可返回修订 | `status=zero` + `zero_reason` | ✅ 改「A 从第 1 周起就一直领先」→ 零匹配，反证「第 1 周 A=2、B=4，A 并未全程领先」 |
| 80–90s | 查看反馈来源，重开一轮 | 顶部标明在线模型/本地规则/手动选关系；重开后旧稿、旧筛选、揭晓清空 | `mode_label`；`POST /api/round` | ✅ 徽标「本地规则（离线兜底）」；重开后输入框、候选筛选、揭晓均清空 |
| 附 | 点开「90 秒演示」 | 三个固定步骤可一键回放，固定目标便于重复 | `POST /api/demo/round` + `GET /api/demo` | ✅ 三步状态 ambiguous → unique → zero，autodemo 参数可自动复跑 |

## 复验命令（可重跑）

```bash
cd project_J_背对背讲图/demo

# 1) 引擎 + 接口测试（独立子进程 + 临时端口，不占用 8787）
python3 -m unittest discover -s tests -v

# 2) 隔离验收（四组请求正文逐字比对，写 eval/isolation_report.json）
python3 eval/isolation_check.py

# 3) 模型 6 用例（无 Key 输出 skipped_no_model，不产生模型结论）
python3 eval/run_eval.py
```

2026-12-02 本机实测：

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 引擎 + 接口测试 | `python3 -m unittest discover -s tests -v` | **Ran 51 tests — OK（51/51）** |
| 隔离验收 | `python3 eval/isolation_check.py` | **PASS（9/9 检查）**：四份模型 `request.body` 逐字相同；正文无目标/顺序/槽位/揭晓标签/数列；四组剩余候选映射回图 key 均为 `A` |
| 模型 6 用例 | `python3 eval/run_eval.py` | **skipped_no_model（未验证）**。留出集本地规则基线 4/6，开发示例集 6/6；均不作为模型结论 |
| 90 秒脚本化复跑 | `?autodemo=ambiguous/distinguish/contradict/reveal` + CDP 真实点击 | **4 种状态全部命中；9 步人工操作等价流程全部 PASS**（填稿→交给搭档→点追问→唯一→揭晓→重开清空→零匹配→换一题→手动模式） |
| 手机 390px 布局 | CDP `Emulation.setDeviceMetricsOverride` | **390/390 无横向溢出**；四状态截图见下；非真机、非移动网络 |
| 本机接口延迟（5 次中位数） | `/api/round` 0.6ms；`/api/analyze` 0.5ms；`/api/reveal` 0.5ms | 本地进程内调用，不含公网 |

## 截图证据（`docs/evidence/`）

| 文件 | 内容 |
| --- | --- |
| `web-desktop-initial.png` | 1440px 首屏：左右背对背、目标图、空状态、模式徽标 |
| `web-desktop-ambiguous.png` | 多解：2 张候选 + 追问卡 |
| `web-desktop-distinguish.png` | 补句后唯一：甲被排除、乙成立，证据周次高亮 |
| `web-desktop-contradict.png` | 零匹配：反证、分析轨迹 多解→唯一→零匹配 |
| `web-desktop-reveal.png` | 揭晓：乙「晚反超」、两步历史 |
| `web-desktop-unparsed.png` | 无法判断：「这句话还无法判断」+ 改稿/手动建议 |
| `web-desktop-manual.png` | 手动选关系：勾选关系后筛图，徽标「手动选关系」 |
| `web-mobile-initial/ambiguous/unique/reveal.png` | 390px 四状态，无横向溢出 |

说明：桌面截图底部因 headless 的 sticky header 重绘有伪影，交付截图已按内容裁切；
390px 截图用 CDP 设备模拟（本机 headless 最小窗宽 500px，直接 `--window-size=390` 会裁切，
不是布局问题）。

## 本次实测记录

| 项 | 结果 |
| --- | --- |
| 本机 1440px 五状态截图 | ✅ 已生成并逐张检查 |
| 手机 390px 布局（模拟） | ✅ 无横向溢出；非真机 |
| 6 步本地流程（脚本化） | ✅ 全部命中；**未做真人 90 秒计时** |
| 隔离四组 | ✅ PASS（9/9） |
| 模型 6 用例 | ⏸ skipped_no_model（未验证，无 Key） |
| 公网 URL / 手机移动网络 | ❌ 未完成（部署后补） |

## 已知未验证项

- 公网部署、手机移动网络、无登录公开链接（部署后补测）。
- 在线模型抽取质量与 6 用例门槛（无 Key，`eval/model_report.json` 明确 `verified:false`）。
- 真人陌生评委的 90 秒耗时与表现（本页只记录开发侧脚本化复跑，不作为真人数据）。
- 手机真机（当前只做了 390px 尺寸的浏览器模拟）。
