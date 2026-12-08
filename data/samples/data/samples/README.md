# 3 号 · 训练样本、标注规范与数据质检

这是 3 号的当前冻结交付（v1.1）：一套可复跑、可质检、可直接训练的 SFT 数据集，以及给 4、5、7 号的交接材料。

数据底座是 2 号的 `atc-role1-full-20261208-v2` 快照（49 条证据、33 条关联）；证据编号、版本和原文全部从快照读取，不手写编号。

## 交付内容

| 路径 | 内容 | 给谁 |
|---|---|---|
| [`ANNOTATION_SPEC.md`](ANNOTATION_SPEC.md) | 标注规范：字段、题型、状态、配对、划分、写作规则 | 全组 |
| [`schema/sample.schema.json`](schema/sample.schema.json) | 单条样本的 JSON Schema | 4、5、7 号 |
| `data/atc-sft-v1.1.jsonl` | 全量冻结集 126 条（含 `split`） | 4、7 号 |
| `data/train.jsonl` / `data/dev.jsonl` | 101 / 25 条划分结果 | 4 号 |
| `data/train.messages.jsonl` / `data/dev.messages.jsonl` | 已渲染的 `messages` 训练格式 | 4 号 |
| `data/dev_cases_role5.jsonl` | 追问、缺证据、部分回答的开发用例 | 5 号 |
| `data/manifest.json` | 条数、题型、分组、内容摘要 | 7 号 |
| `tools/build_dataset.py` | 由样本定义生成编号、划分与 JSONL | 3 号维护 |
| `tools/validate_samples.py` | 质检脚本，输出 `reports/qc-report.md` | 3、7 号 |
| `tools/render_sft.py` | 把样本渲染成 system/user/assistant | 4 号 |
| `reports/qc-report.md` | 最近一次质检结果与覆盖统计 | 4、7 号 |

## 一分钟复跑

在 `data/samples/` 目录执行：

```powershell
python -X utf8 -B tools/build_dataset.py       # 生成数据与 manifest
python -X utf8 -B tools/validate_samples.py    # 质检，0 错误才交付
python -X utf8 -B tools/render_sft.py          # 生成 messages 训练文件
```

期望输出：`126 条（train 101 / dev 25）`、`错误 0`、输入证据覆盖 `49 / 49`、参考答案引用覆盖 `48 / 49`。

## 数据集概览

| 项目 | 数值 |
|---|---|
| 样本总数 | 126 |
| train / dev | 101 / 25 |
| 配对 | 8 组（齐全版 + 缺证据版） |
| 题型 | single 28、cross_clause 25、condition_exception 19、version 18、missing_condition 22、out_of_scope 14 |
| 输入证据覆盖 | 全部 126 条样本的 `provided_evidence_ids` 去重后为 49 / 49，即每条快照证据至少作为一次输入提供给模型。manifest 中的 `evidence_used` 按此口径统计。 |
| 参考答案引用覆盖 | 全部子问的 `gold_evidence_ids` 去重后为 48 / 49。余下 1 条仅出现在输入证据中，编号见质检报告。 |
| 训练集动作分布 | answer 62、ask_user 10、state_insufficient 25、answer_with_gap 4 |
| 状态分布 | supported / needs_input / insufficient 三类均有，dev 集三类齐全 |
| 内容摘要 | 见 `data/manifest.json` 的 `content_sha256` |

设计要点：

- **不是闭卷问答**：每条只给“本次检索到的证据”，缺证据版通过拿掉关键证据来训练“说明缺口”。
- **配对成组**：`P01`–`P08` 各有齐全版与缺证据版，两版同组同划分，可直接做“补查前后”对照。
- **v1.1 补上追问示范**：训练集新增 10 条 `ask_user`，分布在 10 个独立情景组（能见度、尾流、高度表、执勤、酒精、飞行计划、外航、无人机、紧急阶段、版本），与开发集的 12 道追问题不重叠。
- **dev 覆盖关键行为**：含 12 道缺条件追问、缺证据部分回答和旧版缺口题；14 道库外题在 train，避免 dev 全是“不会答”。
- **终测不在这里**：`split` 只有 `train` / `dev`；终测题由 7 号独立保管。

## 交接与验收

### 给 4 号（训练）

- 入口：`data/train.messages.jsonl`（`messages` 格式，system / user / assistant 三段）。
- 原始字段：`data/train.jsonl`，字段定义见 `ANNOTATION_SPEC.md` 第 3 节。
- 验收：能读取、能跑通一小批训练、能重载推理；日志显示样本数与 `manifest.json` 一致。
- 已知限制：126 条适合课程规模的小批次实验；继续扩到 150–200 条时，版本号递增为 `v1.2`。

### 给 5 号（流程联调）

- 入口：`data/dev_cases_role5.jsonl`（17 条：12 条追问、1 条部分回答、4 条纯证据不足），覆盖三类动作：
  - `ask_user`：缺跑道状态、机型、高度层等，系统应先追问；
  - `state_insufficient`：库外题、旧版本缺失，系统应说明缺口；
  - `answer_with_gap`：多子问里一部分可答、一部分缺证据。
  其中 4 条为 train 划分，只用于联调演示，不参与终测。
- 验收：三种情况都能从接口跑通，且最终引用的证据编号能在快照里回查。

### 给 7 号（评测）

- 评分口径：逐子问比对 `status` 与 `gold_evidence_ids`；“全部证据覆盖”按子问计，不按整题计。
- 终测隔离：3 号不生产终测题；7 号另建 50–60 题，题目与标签不入本目录。
- 复跑：`python -X utf8 -B tools/validate_samples.py`，报告写入 `reports/qc-report.md`。

## 已知缺口

1. **没有旧版本原文**：快照只有 MHL-2025 与 KGZ-2022 各一版。四道“旧版差异/旧版效力”题按设计标为 `insufficient`，不是标注遗漏；等 1 号补旧版后再升级为可答题。
2. **1 号有 4 处例外字段待复核**（见 `database/snapshots/.../ingest-review.json`）。复核后要检查 g-duty、g-emergency 等组的相关样本，并同步修订参考结论。
3. **1 号部分条款的 `applies_to` / `conditions` / `exceptions` 为空**：本批样本的结论只依据原文与版本元数据，不依赖这些待补字段；字段补齐后可增加“条件与例外”题。
4. **样本量 126，处在目标区间下沿**：本批已补训练集追问并扩量；继续扩到 150–200 条时沿用同一规范，版本号递增为 `v1.2`。

`ask_user` 在训练集为 10 条、开发集为 12 条。4 号需基于 v1.1 重新微调；v1.0 训练的模型没有追问示范，不能用于追问能力评估。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| atc-sft-v1.0 | 2026-12-08 | 首轮冻结 86 条；8 组配对；输入覆盖 49/49、参考答案引用覆盖 46/49；质检 0 错误 |
| atc-sft-v1.1 | 2026-12-08 | 按交接记录补训练集追问：新增 40 条，总数 126；train `ask_user` 从 0 增到 10，新增 10 个独立追问情景组；参考答案引用覆盖 48/49；质检 0 错误。4 号需重新微调。 |
