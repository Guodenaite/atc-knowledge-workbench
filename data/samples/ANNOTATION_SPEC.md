# 空管问答 SFT 样本标注规范 v1.0

本规范规定 3 号交付的样本长什么样、怎么出题、怎么判“答对”。所有样本以 `schema/sample.schema.json` 为准，数据由 `tools/build_dataset.py` 生成、`tools/validate_samples.py` 质检。

- 适用：`atc-sft-v1.1`（126 条）及后续批次。
- 依据：`database/snapshots/atc-role1-full-20261208-v2` 快照（49 条证据、33 条关联）。
- 对齐：状态名与 `AGENTS.md` 一致（`supported` / `needs_input` / `insufficient`）。

---

## 1. 一条样本是什么

一条样本 = **一次问答的完整标注**：用户问题、本次检索到的证据、逐子问的参考结论与证据、系统应有的动作。

它同时服务三个用途：

| 用途 | 用到的字段 |
|---|---|
| SFT 训练 | `question` + `provided_evidence_ids` → `sub_questions` + `expected_action` |
| 自动评测 | `gold_evidence_ids`、`status`、`rubric` |
| 5 号流程联调 | `expected_action`、`expected_followup`、缺证据变体 |

**硬规则：样本不是闭卷问答。** 模型只能看到 `provided_evidence_ids` 里的证据；缺证据版就是靠“本次没检索到某条”来训练“说明缺口”。

---

## 2. 证据与编号

- 证据编号只能来自 2 号快照，格式 `文件-版本-条号-证据序号`，如 `MHL-2025-262-001`、`KGZ-2022-006-001`。
- **不得自造编号**，不得把条款编号当证据编号（`MHL-2025-262` 是条款，`MHL-2025-262-001` 才是证据）。
- 同一文件同一条号跨版本时必须是不同证据编号；引用前先确认版本。
- `provided_evidence_ids` 是本次“检索结果”；`gold_evidence_ids` 是“足以支持该子问结论的最小证据集”。
- `gold_evidence_ids ⊆ provided_evidence_ids`（`supported` 子问必须满足）。
- 版本元数据题（如“什么时候生效”）允许 `answer_basis = version_metadata`、证据为空，但必须在 `notes` 说明。

---

## 3. 字段定义

| 字段 | 必填 | 说明 |
|---|---|---|
| `dataset_version` | 是 | 如 `atc-sft-v1.0`，随数据变更递增 |
| `sample_id` | 是 | `R3-0001`，全库唯一，不复用 |
| `group_id` | 是 | 情景组。同一组只能落在一个 split，防止同题换说法泄漏 |
| `pair_id` | 否 | 配对编号 `P01`；齐全版与缺证据版共用 |
| `variant` | 是 | `complete` 或 `missing_evidence` |
| `split` | 是 | `train` / `dev`；**不得出现 `test`**（终测由 7 号独立保管） |
| `type` | 是 | 六类题型之一，见第 4 节 |
| `answer_basis` | 是 | `evidence`（引用条款）或 `version_metadata`（只用版本信息） |
| `question` | 是 | 用户原话，可含多个子问；不要写成考卷题干 |
| `provided_evidence_ids` | 是 | 本次可用证据；无证据填 `[]` |
| `sub_questions` | 是 | 至少 1 个，见下 |
| `expected_action` | 是 | `answer` / `ask_user` / `state_insufficient` / `answer_with_gap` |
| `expected_followup` | 条件 | `ask_user` 时必填，写成可直接发给用户的一句追问 |
| `rubric.must_cite` | 是 | 必须出现的证据编号；默认取该样本全部 gold 的并集 |
| `rubric.must_not` | 是 | 明确禁止的错误，如“把7500与7700写反” |
| `notes` | 是 | 出题意图、边界说明、待复核项；无则空串 |

子问字段：

| 字段 | 说明 |
|---|---|
| `sub_id` | `q1`、`q2`…，顺序即回答顺序 |
| `text` | 该子问的规范化问法 |
| `reference_conclusion` | 参考结论。必须能由 gold 证据直接支持，不改写法律含义 |
| `gold_evidence_ids` | 支持该结论的证据；`needs_input` / `insufficient` 必须为空 |
| `status` | `supported` / `needs_input` / `insufficient` |

---

## 4. 六类题型

| `type` | 考什么 | 典型问法 | v1.1 条数 |
|---|---|---|---|
| `single` | 单条款事实 | “管制服务分几类？” | 28 |
| `cross_clause` | 多条款/多法规组合 | “服务分几类？管制服务又分几类？” | 25 |
| `condition_exception` | 条件、例外、阈值 | “什么情况下可以飞越城市上空？” | 19 |
| `version` | 版本、生效日期、同条号跨法规 | “现行民航法什么时候施行？” | 18 |
| `missing_condition` | 缺用户条件，应追问 | “今天能顺风落地吗？” | 22 |
| `out_of_scope` | 库外问题，应承认不足 | “CPDLC 服务规范是什么？” | 14 |

出题配额按“覆盖题型”而不是“平均分配”。同一情景（如顺风起降）下的不同问法放同一 `group_id`。

---

## 5. 状态与预期动作

| 子问状态 | 含义 | 允许的 `expected_action` |
|---|---|---|
| `supported` | 证据足够，可下结论 | `answer`、`answer_with_gap` |
| `needs_input` | 缺用户侧条件，不能替用户假设 | `ask_user`、`answer_with_gap` |
| `insufficient` | 库内证据不足，不能硬答 | `state_insufficient`、`answer_with_gap` |

约束（质检脚本会查）：

- `answer`：所有子问必须 `supported`。
- `ask_user`：至少一个 `needs_input`，且 `expected_followup` 非空。
- `state_insufficient`：所有子问都是 `insufficient`。
- `answer_with_gap`：至少一个 `supported`，且至少一个 `needs_input` 或 `insufficient`。

**不要把“不知道”写成“可以”或“不可以”。** 缺条件与库外是两回事：前者追问，后者说明缺口。

---

## 6. 配对样本

同一道多子问题出两版：

- `complete`：`provided` 含全部 gold，所有子问 `supported`。
- `missing_evidence`：从 `provided` 中拿掉一条关键证据，对应子问改为 `insufficient`，其余子问保持可答，`expected_action = answer_with_gap`。

约束：

- 两版 `pair_id` 相同、`group_id` 相同、`split` 相同、`question` 文本相同。
- 缺证据版必须在 `rubric.must_not` 写明“不得编造缺失条款内容”。
- 配对用于训练“部分回答 + 标缺口”，也用于 7 号比较“补查前后”。

---

## 7. 分组与划分

- `group_id` 按情景聚组；同组样本整体进 `train` 或 `dev`。
- 当前划分：`train` 101 / `dev` 25；`dev` 覆盖追问、缺证据、版本、跨法规。
- 追问样本在训练集与开发集分开：train 10 条、dev 12 条，分属不同 `group_id`，避免同题泄漏。
- 终测集不在这里产生。7 号另建 50–60 题，题目与标签独立保管。
- 新增样本若属于已有情景，必须并入该组并沿用该组 split；新情景才新建组。

---

## 8. 写作规则

1. **结论可回原文**：每条 `reference_conclusion` 都能在 `gold_evidence_ids` 的原文里找到依据；不改写“应当/可以/不得”等规范词。
2. **一条子问一个结论**：不要把三个问题塞进一个子问；不要让一个子问需要两套互不相关的证据。
3. **引用格式统一**：结论后写（依据：`EV-...`）；多证据用顿号分隔。
4. **不补全法律空白**：条文说“按照规定无需取得的除外”但库里没有清单时，标 `insufficient`，不要凭常识补。
5. **问题像用户**：用“今天这架飞机能顺风落地吗”，不用“请根据第二百八十四条判断……”。
6. **禁止编造**：条号、日期、阈值、机关名称都必须来自证据或版本元数据。
7. **不写终测题**：终测由 7 号独立建立，3 号只提供字段口径与评分规则。

---

## 9. 质检项

`tools/validate_samples.py` 自动检查：

- 字段齐全、枚举合法、`sample_id` 唯一、`sub_id` 连续；
- 所有证据编号存在于快照；
- `supported` 必有 gold 且有结论；`needs_input` / `insufficient` 必无 gold；
- `gold ⊆ provided`；
- `expected_action` 与子问状态组合一致；
- 配对一齐全一缺证据、同组同划分同问题；
- 同组不跨 split；
- 重复题检测（归一化后）；
- 题型与证据覆盖统计。

人工复核：1 号核法规含义；未写该题答案的同学抽查 10%；修改后重跑脚本并更新 `reports/qc-report.md`。

---

## 10. 变更流程

1. 改 `tools/sample_defs.py`（内容）或 `tools/build_dataset.py`（编号/划分逻辑），**不要手改 JSONL**。
2. 重跑 `build_dataset.py` → `validate_samples.py` → `render_sft.py`。
3. 数据版本递增（`atc-sft-v1.1`），在 `reports/qc-report.md` 与交接记录里写明变更条数与受影响编号。
4. 通知 4、5、7 号；4 号确认能读、能训，才算交接完成。
