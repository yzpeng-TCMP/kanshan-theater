# 背对背讲图 · 验收测试与模型评估说明

本目录是独立验收（QA）产物，只读取服务端代码与数据，不改
`app.py` / `engine.py` / `model_client.py` / `data/` / `web/`。

## 文件

| 文件 | 作用 |
| --- | --- |
| `../tests/test_engine.py` | 引擎与题库验收（stdlib unittest）：数据不变量、复盘 8 句对照、第三套题、证据周次/读数、追问、零匹配反证、手动关系表、模型 JSON 归一化、模型消息隔离、peak_order 严格早回归。 |
| `../tests/test_api.py` | HTTP 接口验收：自己起真实子进程服务（临时端口 + `ZJ_MODEL_FAKE=1`），用 `http.cookiejar` 维持 Cookie，覆盖 round/analyze/reveal/demo/manual/错误码/隔离四组/静态页。 |
| `cases_holdout.json` | **真正的留出集（holdout，模型门槛）**：6 条新句子，期望在任何抽取/模型调用之前按数列手工写死；不用于本地规则调试。 |
| `cases.json` | 开发用示例集：保留作本地规则基线与接口联调参考，**不再作为模型门槛**。 |
| `run_eval.py` | 模型验收入口：配置齐全时逐条调用 `model_client.extract` + `engine.filter_candidates`，**默认用 holdout 评门槛**（≥5/6 且矛盾句零匹配）；未配置时输出 `skipped_no_model` 且只跑本地规则基线。结果写 `model_report.json`。 |
| `isolation_check.py` | 隔离验收入口：四组「目标 A/B × 顺序 AB/BA」请求正文逐字比对，结果写 `isolation_report.json`。 |
| `model_report.json` | 最近一次 `run_eval.py` 的实测结果（当前为本机无 Key 的跳过记录 + 两套用例的本地规则基线）。 |
| `isolation_report.json` | 最近一次 `isolation_check.py` 的实测结果（脱敏请求正文 + 四组 remaining 对照）。 |

## 怎么跑

```bash
cd project_J_背对背讲图/demo

# 1) 引擎 + 接口测试（自动找空闲临时端口，不占用 8787/8790；finally 杀掉子进程）
python3 -m unittest discover -s tests -v

# 2) 隔离验收（PASS/FAIL 摘要 + eval/isolation_report.json）
python3 eval/isolation_check.py

# 3) 模型 6 用例（无 Key 输出 skipped_no_model；有 Key 才产生模型结论）
python3 eval/run_eval.py                  # 有真实模型时默认用 holdout 评门槛
python3 eval/run_eval.py --model-set both # 可选：dev 示例集也调用模型（门槛仍看 holdout）

# 真模型实测（示例）：
export ZJ_MODEL_BASE_URL="https://api.deepseek.com/v1"
export ZJ_MODEL_NAME="deepseek-chat"
export ZJ_MODEL_API_KEY="sk-..."
python3 eval/run_eval.py

# 4) 前端 90 秒流程的人工复跑见 ../docs/ACCEPTANCE.md
```

`run_eval.py` 的判定：每条用例按 `expect.kind` 判 `keys`（留下的图 key 集合）/
`zero`（零匹配）/ `ask_or_unparsed`（含糊→追问或待澄清）。门槛为 **holdout ≥5/6 且矛盾句零匹配**。
`ZJ_MODEL_FAKE=1` 是隔离验收的测试替身，返回本地规则结果，**不算**模型验证，
`run_eval.py` 会输出 `skipped_fake_mode`。

## 本次实测结果（2026-12-02，macOS，Python 3.9.19，本机临时端口）

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 引擎 + 接口测试 | `python3 -m unittest discover -s tests -v` | **Ran 51：51 / 51 通过**（`test_engine.py` 35 + `test_api.py` 16） |
| 隔离验收 | `python3 eval/isolation_check.py` | **PASS**（9 项检查全 PASS；四份 `request.body` 逐字相同；四组 `remaining` 映射回图 key 均为 `A`） |
| 模型 6 用例（holdout 门槛） | `python3 eval/run_eval.py` | **skipped_no_model**（本机无 `ZJ_MODEL_BASE_URL/NAME/API_KEY`，未产生模型结论，`gate.evaluated=false`） |
| 本地规则基线 · 开发集 | 同上 | 6 / 6 达到预期（仅参考，**不等于模型通过**） |
| 本地规则基线 · 留出集 | 同上 | **4 / 6 达到预期**（仅参考；说明本地规则没有覆盖全部口语说法，见下） |

未验证项：

- 在线模型抽取质量：本机无 Key，本轮未调用真实模型，**不得记为模型通过**；配置 Key 后重跑
  `python3 eval/run_eval.py`，以 `model_report.json` 的 `model.status == "verified"` 与 `gate` 为准。
- 隔离验收使用 `ZJ_MODEL_FAKE=1`：验证的是 `engine.build_llm_messages` + `model_client`
  构造并记录的真实请求正文（测试替身不联网），不是模型供应商网络链路；模型未配置，无法在
  真实模型上复核。
- 手机/公网/90 秒真人流程不属于本目录，见 `../docs/ACCEPTANCE.md` 的「已知未验证项」。

## 两套用例的区别

- **`cases_holdout.json`（留出集，模型门槛）**：6 条**新句子**，与开发集、复盘 8 句均不重复；
  期望先按 `data/charts.json` 手算写死（文件里 `frozen_at`），之后不因任何抽取结果修改。
  本地规则没有在这 6 句上调试过；如果达不到预期，只记录基线，不改规则、不改期望。
- **`cases.json`（开发用示例集）**：早期联调用的 6 句，本地规则当前 6/6。**它只是基线，
  可能是过拟合**：换到留出集后本地规则只有 4/6，说明这些句式更接近规则词典的覆盖范围，
  不能拿开发集的 6/6 当作模型或系统的泛化能力证据。

### 留出集 6 条与期望（`cases_holdout.json`）

| id | 类别 | 套题 | 讲稿 | 期望 | 本地规则基线 |
| --- | --- | --- | --- | --- | --- |
| `holdout_colloquial_cross_late` | 口语改写 | trend_cross | 开头 B 比 A 高，但到第四周 A 一下子超了过去 | 只留 A（晚反超） | 未达：本地规则整句 unparsed |
| `holdout_colloquial_peak_early` | 口语改写 | peak_order | B 在第二周就到顶，A 等到第三周 | 只留 B（B 早达峰） | 达到 |
| `holdout_colloquial_delta_more` | 口语改写 | delta_size | 两条线都在往下掉，不过 B 掉得更狠 | 只留 B（B 降幅更大） | 未达：把「B 掉得更狠」抽成 trend B down，两张都留 |
| `holdout_vague_second_half` | 含糊 | trend_cross | B 组后半程到底怎么样，我也说不好 | 追问或待澄清，不得排除任何一张 | 达到（unparsed） |
| `holdout_contradiction_peak_week5` | 矛盾 | peak_order | B 组在第五周才达到最高 | 零匹配（门槛硬性要求） | 达到（两张 B 峰值分别在第 2/4 周） |
| `holdout_gap_wider` | 关系直述 | delta_size | 两组的差距越拉越大 | 只留 B（B 降幅更大） | 达到 |

覆盖：3 条口语改写、1 条含糊、1 条矛盾、1 条关系直述；三套题各 2 条。

### 开发用示例集 6 条（`cases.json`，仅基线参考）

| id | 类别 | 套题 | 讲稿 | 期望 |
| --- | --- | --- | --- | --- |
| `colloquial_late_cross` | 口语改写 | trend_cross | 前两周 B 还压着 A，从第四周开始 A 就翻过来了 | 只留 A（晚反超） |
| `colloquial_early_cross` | 口语改写 | trend_cross | A 是第三周追上并且超过 B 的 | 只留 B（早反超） |
| `vague_second_half_bad` | 含糊 | peak_order | B 组后半程不太行 | 追问或待澄清 |
| `contradiction_always_lead` | 矛盾 | trend_cross | A 一直比 B 高 | 零匹配 |
| `peak_late_order` | 关系直述 | peak_order | B 的峰值比 A 晚了 | 只留 A（B 晚达峰） |
| `delta_a_drops_more` | 关系直述 | delta_size | 两组都在往下走，但 A 掉得更多 | 只留 A（A 降幅更大） |

> `run_eval.py` 的模型路径与门槛判定已在**临时副本**里用本地 OpenAI 兼容桩自测过
> （桩返回「正确抽取」时 holdout 6/6 → 门槛通过；桩返回错误关系时门槛不通过；无 Key 时
> 仍输出 skipped）。这些自测**没有**写入交付的 `model_report.json`，交付报告仍如实记录
> 「未验证」。真实模型质量的结论只能在配置 Key 后由 `model_report.json` 给出。

## 验收期间发现并已修复的核心 bug（保留回归用例）

**`peak_order` 在两组同一周达峰时判错（违反「严格早」语义）。**

- 发现时的复现（纯引擎，`trend_cross` 两张图的 A、B 峰值都在第 5 周）：
  ```bash
  cd project_J_背对背讲图/demo
  python3 - <<'PY'
  import engine
  s = engine.get_set("trend_cross")
  f = engine.make_fact("peak_order", {"earlier": "B"})
  for chart in s["charts"]:
      print(chart["key"], engine.evaluate_fact(f, chart["series"]))
  PY
  ```
- 修复前：`trend_cross/A`、`trend_cross/B`、`delta_size/B` 三处 `holds=True`，`why` 还写
  「B 组更早」；API 复现 `POST /api/analyze {"text":"B 比 A 早达峰。","mode":"local"}`
  在 trend_cross 一局里得到 `status=ambiguous`、remaining 两张，期望 `status=zero`。
- 修复后（Lead，2026-12-02 17:28）：同周达峰时两侧 `holds=False`，`fail_why` 形如
  「两组都在第 N 周达峰，没有谁更早（要求严格早于另一组）」；API 复现得到 `status=zero`、
  两张图的 `excludes[].why` 都是上面这句可核对的反证。
- 回归用例：`tests/test_engine.py::PeakOrderEqualWeekRegressionTest`，对数据里每张
  「两组同周达峰」的图断言两个方向都判 False，防止回归。

## 与契约修订相关的口径（避免误判）

1. **`/api/round`、`/api/demo/round` 下发 `speaker_target.series`**（2026-12-02 修订）：
   只有数列，不含槽位/标签/内部 key。测试因此断言「不含量化身份」：响应全文不出现
   `target_key` / `target_slot` / `target_label` / `reveal_label` 与六个揭晓标签，但**不**
   断言 `speaker_target` 不存在；同时校验它只有 `series` 键、数列恰为两张候选之一。
2. **`/api/analyze` 的 `candidates[]` 增加 `series`**（同批修订）：测试按兼容方式读取，
   `series` 只用于画图，不参与 remaining 判定。
3. **「同套两图只差 B 组数列」只适用于第 1、2 套。** 第 3 套 `delta_size` 的 A 组数列按设计
   不同（`CONTEXT_COLD.md` D6/§3：为区分「A 降幅更大 / B 降幅更大」，A 分别 12→4、12→8）。
   测试对第 1、2 套断言该不变量，对第 3 套改为锁定 `CONTEXT_COLD.md` §3 的设计数列并验证
   其区分关系（降幅比较、差距走向、B 第 2 周持平）。
