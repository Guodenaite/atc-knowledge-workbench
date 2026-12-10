# 交接记录

| 阶段 | 提供方 → 接收方 | 入口或交付物 | 当前状态 |
|---|---|---|---|
| A–B | 2 → 3、5、6、7 | [快照、证据编号与复跑命令](../database/examples/role1_a/README.md) | 已入库，接收方按说明复跑 |
| A | 6 → 2、4、5 | 桌面分支的模拟会话，核对证据编号、模型身份、事件及图谱关系 | 待接口联调 |
| A–B | 5 → 4、6 | [会话接口草案、启动命令和请求样例](../services/agent/README.md)，以 `KGZ-2022-006-001` 验证原文回查 | 模拟可跑，已按仓库模型样例核对字段并在 6 号预览副本验证原文回查。待 6 号确认桌面 POST 接入 |
| C | 5 → 6、7 | [首轮查证接口和 v2 请求样例](../services/agent/README.md)，单题及两子问可回查各自的原文 | v2 知识库和 4 号 mock 网关已实测。结构化作答用固定响应验收，真实模型与桌面 POST 接入待验证 |
| D | 5 → 6、7 | [补查开关和图谱复跑](../services/agent/README.md#复跑两种模式)，同题在开启时沿关联回查 `MHL-2025-034-001` | v2 与 mock 实测补查次数 0 / 1，事件和图谱引用同次回查的原文。目标子问二次作答用固定模型响应验证 |
| E | 5、6 → 7 | [启动阅读台](../README.md#运行引文阅读台)。用「问问题」从同一次会话核对所选模型、实际模型、查证过程及图谱连线原文 | 浏览器真实可跑。v2 上从 mock 切换到本机 Qwen2.5 0.5B 和 1.5B，两次真实模型都引用 `MHL-2025-262-001`。已验证关联连线回查和 Agent 断连提示。组内云端与实验室模型待各自入口验收 |
| F | 5 → 7 | [同题对照及复跑命令](../services/agent/README.md#给-7-号的同题对照)。固定 v2 快照、模型、首查方案与 `top_k=3`，只切换补查开关 | 真实可跑。mock 与本地 Qwen2.5 1.5B 各实跑 6 次，三组覆盖直接作答、补查新增 `MHL-2025-034-001`、补查后仍缺证据。待 7 号独立复跑并记录结果 |
| F（完善） | 5 → 6、7 | `role5/agent-hardening`，[查证接口与续查样例](../services/agent/README.md#续查一个需要选择法规的子问) | 真实可跑。7 号公开问句命中 `KGZ-2022-006-001`，重号选择后定位 `MHL-2025-031-001`。原版 Qwen3-14B 和 v1.1 经实验室隧道实跑，各通过三组补查开关对照及一次条号歧义追问。等待 7 号独立评测 |
| F（检索修复） | 5 → 2、6、7 | `role5/retrieval-recovery`，[问句、续查及补查回放](../services/agent/README.md#复跑两种模式) | 固定 `41e0bd0`、v2 快照、`top_k=3`。已公开候选题的 50 个子问首查命中由 1 增至 38，补查后为 40。三道带上下文的重号题均返回两项候选。另用 Qwen3-14B 原版和 v1.1 通过 8 次公开样例检查。待 7 号用 `qwen-plus` 和独立题评测全量答案 |
| F（复核 2 号反馈） | 5 → 2、7 | 同一 v2 快照、`top_k=3`。保留问句中的专业词。首查只命中通用词时，可在原法规和版本范围内补查一次 | 相比 `36f66bd`，相同 50 个子问的参考证据命中从首查 38、补查后 40 提升至 41、43。两阶段均未丢失原有命中，三道重号题仍各有两项候选。第三条公开样例涉及两份法规，等 7 号确认接受的引文范围 |
| F（提词与补查复验） | 5 → 2、7 | `role5/retrieval-recovery`，[短词、弱匹配、版本与重号回放](../services/agent/README.md#复跑两种模式)。固定 v2 快照、`top_k=3` 和模拟网关 | 相比 `4bebb87`，同一批 50 个子问首查由 41 提升到 45，补查后由 43 提升到 49。两阶段均无原有命中丢失，补查后无空结果。剩余跨法规服务分类题的参考条款排第 8，待 7 号确认可接受的引用。整题答案由 7 号独立评测 |
| B | 6 → 7 | 桌面安装包、启动步骤和模拟会话 | 待交付及干净机试装 |
| B | 4 → 5、6 | [模型网关、菜单状态与错误格式](../services/models/README.md)，[接口样例](../contracts/models.example.json)；`python -B -m atc_models serve` 后在 `127.0.0.1:8766` 调用 | `mock`、两个 14B 与 `qwen-plus` 真实可跑；`deepseek-chat` 未用真实密钥验证 |
| D（联调） | 2 → 3、5、6、7 | [v2 知识库快照、证据清单和复跑命令](../database/snapshots/atc-role1-full-20261208-v2/README.md) | 真实可跑，待接收方复跑 |
| D（短查询） | 2 → 5、6、7 | [短查询接口、10 条对照和证据回查演示](../database/examples/role1_v2/README.md) | 真实可跑，待接收方复跑 |
| D（查询效率） | 2 → 5、6、7 | [固定快照的查询效率对照](../database/examples/role1_v2/README.md#同一快照的查询效率) | 真实可跑，待接收方复跑 |
| D（批量回查） | 2 → 5、6、7 | [v1.2 批量原文接口与复跑](../database/examples/role1_v2/README.md#批量回查关联证据) | 真实可跑，待接收方复跑 |
| D（索引与缓存） | 2 → 5、6、7 | [条号索引与重复查询对照](../database/examples/role1_v2/README.md#快照条号索引与查询缓存) | 真实可跑，待接收方复跑 |
| D（训练样本） | 3 → 4、5、7 | [首轮冻结数据及复跑入口](../data/samples/README.md) | 生成、质检与训练格式渲染已复跑，待 4 号试训。 |
| D（实验室模型） | 4 → 5、6、7 | [连接实验室模型](../services/models/README.md#连接实验室模型)：经 SSH 隧道调用 `qwen3-14b` 与 `qwen3-14b-atc-sft` | 真实可跑，权限与密钥向 4 号私下申请 |
| D（微调模型） | 4 → 5、7 | [适配器 `atc-sft-v1.0-r16` 的训练记录、开发集对比与重载入口](../services/models/training/README.md#服务器实测--atc-sft-v10-r16) | 真实可跑，待 7 号复核对比 |
| D（微调模型 v1.1） | 4 → 5、7 | [适配器 `atc-sft-v1.1-r16` 的训练记录与三版对比](../services/models/training/README.md#服务器实测--atc-sft-v11-r16)；`qwen3-14b-atc-sft` 已指向 v1.1，旧版为 `qwen3-14b-atc-sft-v1.0` | 真实可跑，待 7 号复核追问题人工判断 |

交付时填写分支与提交、复跑命令、预期结果和已知缺口。接收方追加测试环境与复跑结果。

## 2026-12-08 · 主分支交接给 5、6、7 号 Agent

本轮集成基于 2 号 PR #5 后的主线 `2a460f6`，纳入 4 号网关 `d486cfd` 和 6 号桌面联调 `cd9f60d`。从最新 `main` 开工，验收时记录本地 `git rev-parse HEAD` 的结果。

**先复现已通过的链路。** 需要 Node.js 22+、Python 3.11+。两个 PowerShell 窗口均从仓库根目录开。第一个启动网关：

```powershell
cd services/models
python -m pip install .
python -B -m atc_models serve
```

第二个运行 `node apps/desktop/preview.mjs`，打开终端输出的本机地址。进入「联调会话」，选择 `mock`，发送一条测试消息。预期页面显示所选模型、实际模型、耗时和调用编号。用编号在 `~/.atc-workbench/logs/model-calls.jsonl` 找到同一次调用，核对 `model_id=mock` 和 `ok=true`。此次合并复测显示 5 个菜单项，HTTP 200，调用编号为 `fb0d9cc38ac7`。下次复跑会生成新编号。

| 接收方 | 下一项工作 | 交回什么 |
|---|---|---|
| 5 号 · Agent 编排 | 用 2 号的 `/lookup` 查条款，按同一快照用 `/evidence-batch` 回查原文，再把问题与证据传给 4 号 `POST /v1/chat`。在会话中保留 `selected_model`、`actual_model`、各子问状态、证据编号和真实补查事件。 | 给 6、7 号直接作答、补查后作答、证据仍不足三份可复跑会话，附接口入口及启动命令。[会话草案](../contracts/session.example.json) · [网关契约](../contracts/models.example.json) |
| 6 号 · 桌面 | 当前首页读取随应用提供的法规节选，「联调会话」真实调用网关，离线证据示例使用固定数据。收到 5 号正式接口后，把回答和引用连接到同一次运行的事件及原文。 | 给 7 号从桌面提问到打开证据的操作步骤，另交 Windows 安装包做干净机验收。 |
| 7 号 · 独立评测 | 复跑上面的桌面链路，再在 `database/` 执行 `python -B -m unittest discover -s tests -q` 与 `python -X utf8 -B -m examples.role1_v2.replay`。 | 记录提交、快照、模型、调用编号及失败案例。本轮 14 个数据库测试通过，10 个短查询完成复跑，已从民航法第三十一条回查到 `MHL-2025-034-001`。 |

4 号的 mock 接口已通过桌面验收。云端、实验室模型及 SFT 的运行验证以各自真实调用记录为准。数据库快照为 `atc-role1-full-20261208-v2`，按 [2 号的知识库说明](../database/README.md) 启动后默认监听 8765，模型网关默认监听 8766。

## 2 号知识库 v2

- 交付分支为 `role2/database-v2`，数据与说明见 [快照提交 `6278cb1`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/6278cb1d3566dd4c32de4ee66cb9dc4635c57e82)。
- 在 `database/` 运行 `python -B -m atc_kb serve --db snapshots/atc-role1-full-20261208-v2/catalog.sqlite3`。使用快照 `atc-role1-full-20261208-v2`，按说明回查原文和复跑双检索。
- 2 号实测 49 条证据、33 条关联，均可回查。按复跑示例从民航法第三十一条查关联，可取回第三十四条的证据。两套检索的样例查询都以空管规则第六条为首条。
- 当前为联调快照。4 处例外标注待资料组复核，接收方实测结果待补。 [数据出处与核查记录](../database/snapshots/atc-role1-full-20261208-v2/ingest-review.json)

## 2 号短查询接口

- 交付分支为 `role2/database-v2`，功能改动见 [v1.1 提交 `ab2328f`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/ab2328f4c257abc7bf19e5576ccca4800470222c)。
- 接口版本 `1.1.0` 新增 `/lookup`。5、6 号按 `data.status` 展示证据、候选法规版本或当前证据缺口。重号选择后带上 `document_id` 或 `version_id` 重查。 [接入字段](../database/README.md#短查询与重号处理)
- 7 号在 `database/` 执行 `python -X utf8 -B -m examples.role1_v2.replay`。预期 10 条对照均通过，并从民航法第三十一条沿关联回查到 `MHL-2025-034-001` 的出处和整条正文。
- 对照覆盖当前 v2 快照的 10 条固定输入，接收方独立复跑待补。

## 2 号查询效率优化

- 交付分支为 `role2/database-v2`，改动见 [查询提速提交 `b554172`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/b55417234b6452f2928c9d92c5bb7181145418a4)。
- 在 `database/` 运行 `python -X utf8 -B -m examples.role1_v2.replay` 和 `python -X utf8 -B -m unittest discover -s tests -v`，验证查询结果、重号处理与证据回查。预期 10 项接口测试通过。
- 同一 v2 快照的 11 个对照场景返回一致。Windows 本机上，民航法第 34 条查询的中位耗时从 9.70 ms 降到 4.30 ms。接收方实测结果待补。

## 2 号关键词优化与批量回查

- 交付分支为 `role2/database-v2`，改动见 [v1.2 提交 `a1d1d0c`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/a1d1d0c1055c2ce72be19578535fc6eab4e4b79a)。
- 5、6 号可将关联的 `evidence_ids` 一次传给 `/evidence-batch`，按 `data.items` 打开原文，按 `data.missing_ids` 处理缺失编号。 [接口输入与输出](../database/README.md#批量证据回查)
- 7 号在 `database/` 执行 `python -X utf8 -B -m examples.role1_v2.replay` 和 `python -X utf8 -B -m unittest discover -s tests -v`。预期空管规则第 5 条关联的 3 条原文与逐条查询一致，12 项接口测试通过。接收方独立复跑待补。

## 2 号条号索引与查询缓存

- 交付分支为 `role2/database-v2`，改动见 [性能提交 `dcb51d7`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/dcb51d720f0aef2dc664ecf0a5bfada8fbbf1935)。
- 7 号在 `database/` 执行 `python -X utf8 -B -m examples.role1_v2.replay` 和 `python -X utf8 -B -m unittest discover -s tests -v`。预期「第31条」列出两个法规选项，带法规或版本的查询定位到对应证据，14 项接口测试通过。
- v2 的 20 条对照返回与基线一致。首次按条号查快照时建立索引。重复关键词查询的本机中位耗时为 2.38 ms，接收方实测结果待补。

## 4 → 6 模型网关联调

6 号在 `role6/desktop-demo` 合入 4 号的 `d486cfd`，已从阅读台“联调会话”复跑。按根目录 README 启动两个服务，选择 mock 并发送消息。浏览器实测拉取 5 个菜单项，按 status 禁用不可用项。实测调用 `bb7c30ea2cba` 返回 HTTP 200、actual_model=mock，对应日志 model_id=mock 且 ok=true。模拟断连后可刷新恢复，离线引文示例可独立运行。这里验收的是本机网关与桌面间的 mock 调用。

## v1.1 数据交付 · 给 4 号

3 号原始交付为 `7d860b0`，已整理为正式目录 `data/samples/`。共 126 条，训练 101、开发 25。训练集有 10 条主动追问示范，开发集有 12 条。输入覆盖 49/49，金标准引用覆盖 48/49。按情景组检查，训练与开发无组间交集。三步重建与渲染已复跑，质检 0 错误。与 v1.0 相比，25 道开发题的编号、messages 输入和目标回答一致。

4 号请在同时包含此交付和训练代码的 `role6/agent-model-integration` 上固定提交号。从同一 Qwen3-14B 基座开始，沿用原实验的 LoRA 参数和解码设置，单独使用 `outputs/atc-sft-v1.1-r16` 输出目录。在新提交上运行训练脚本会默认读取这批 train/dev messages。记录 manifest 的版本和摘要，保留 v1.0 适配器和原评测结果；比较同一开发集上 base、v1.0、v1.1 的追问与引用。当前网关的自训选项对应已交付的 v1.0，新版本部署后请明确标识版本。

## 3 号首轮样本交接 · atc-sft-v1.0

基于快照 `atc-role1-full-20261208-v2`。冻结样本共 86 条，训练 61 条、开发 25 条，含 8 组齐证据／缺证据题对。统计分母是快照中的 49 条不同证据，分子按编号去重：作为模型输入提供过 49 条，作为参考答案的正确依据引用过 46 条。具体编号见[质检报告](../data/samples/reports/qc-report.md)。

- **3 号**：当前训练集的 `ask_user` 为 0 条，全部 12 条主动追问样本在开发集。下一版建议新增不同情景组的追问示例到训练集，保留独立开发题，并记录新版本、划分和计数。
- **4 号**：从 `data/samples/data/train.messages.jsonl` 取小批验证训练、保存、重载和推理，交基座、数据与适配器版本。当前 v1.0 可检查追问表现，不能据此宣称训练集提供过追问示范。
- **5 号**：`dev_cases_role5.jsonl` 含 17 个联调用例，其中 4 个来自训练划分。适合演示补查、追问和部分回答。
- **7 号**：按标注规范独立建立终测集。复跑时从 `data/samples/` 依次执行 `python -X utf8 -B tools/build_dataset.py`、`python -X utf8 -B tools/validate_samples.py`、`python -X utf8 -B tools/render_sft.py`。

## 5 → 6 首轮会话 · UI 分支联调

本地设计分支合入 5 号 `a064031`。「问问题」中的自由输入与建议问题均通过同源 POST 转发到 Agent 的 `/v1/agent/chat`；请求固定 v2 快照并关闭自动补查。启动步骤见根目录 README。先问“第31条？”，预期为需补充法规，再输入“民航法第31条？空管规则第六条？”。mock 实测得到两个子问、两条对应候选原文和两次回查事件。运行编号 `5448968eff4e45738c0d579b611e59af`。点击候选原文后保存专题，刷新可复开。模拟 503 后已通过重试恢复。mock 候选原文不会作为已证实结论保存。真实模型回答质量与自动补查另行验收。
## 4 号实验室模型与 SFT · atc-sft-v1.0-r16

- 交付分支为 `role4/sft`。训练与评测代码为提交 `bb3cf66`，训练记录与评测结果为提交 `a47c0dd`，连接说明与启动参数修正在其后的提交中。
- 接收 3 号 `atc-sft-v1.0`：在实验室 4090 48GB 上用 Qwen3-14B 完成 10 条试训、重载推理，以及 61 条训练、3 轮的正式训练。按开发集损失选第 2 轮（1.1766）。训练参数、数据摘要、样本编号与环境见 [`run_info.json`](../services/models/training/results/atc-sft-v1.0-r16/run_info.json)。
- 开发集 25 条对比：原版与微调版都没有引用证据之外的编号，参考证据召回均为 1.0。追问题中，原版 4 条未引用证据，微调版全部引用。训练集没有追问样本，追问表现只作观察。 [对比与逐条输出](../services/models/training/README.md#服务器实测--atc-sft-v10-r16)
- 一个 vLLM 服务同时提供原版 `qwen3-14b` 与微调版 `qwen3-14b-atc-sft`，菜单 `id` 与网关 `models.toml` 一致。4 号笔记本经隧道调用两者均成功：原版 `f067630ab405` 耗时 17.7 秒、生成 589 个 token，微调版 `65317ce472a6` 耗时 2.8 秒、生成 88 个 token。两条日志的 `returned_upstream_model` 与所选 `id` 一致，可在 `~/.atc-workbench/logs/model-calls.jsonl` 中核对。
- **5 号**：在会话中按菜单 `id` 选择两个 14B 选项，`actual_model` 记录实际 `id`。日常联调可继续用 `mock`。
- **7 号**：微调前后对比使用同一开发集与解码参数，复跑命令见[训练说明](../services/models/training/README.md#服务器上从头跑)。适配器在服务器 `/private/atc_kb/outputs/atc-sft-v1.0-r16/adapter`，需要独立复跑时联系 4 号。
- 已知缺口：服务器不保证全天在线，训练时推理服务停止；云端 `qwen-plus`、`deepseek-chat` 尚未配置密钥实测；`eval_dev.py` 只做格式与引用检查，结论正误需按 3 号评分口径人工判断。

## 4 号 SFT · atc-sft-v1.1-r16

- 交付分支为 `role4/sft-v1.1`。数据为 3 号 `atc-sft-v1.1`（训练 101、开发 25），训练参数与 v1.0 相同。开发集损失由 1.1766 降至 0.7866，选第 3 轮。记录见 [`run_info.json`](../services/models/training/results/atc-sft-v1.1-r16/run_info.json)。
- 开发集 12 条追问题，按人工初判：原版 8 条会索要信息，v1.0 为 0 条，v1.1 为 11 条。v1.1 未追问的是 `R3-0067`。 [三版对比与逐条输出](../services/models/training/README.md#服务器实测--atc-sft-v11-r16)
- vLLM 同时提供 `qwen3-14b`、`qwen3-14b-atc-sft`（v1.1）与 `qwen3-14b-atc-sft-v1.0`，网关菜单与密钥不变。在服务器上用 `/v1/models` 确认三者都已加载。4 号笔记本经隧道调用 `qwen3-14b-atc-sft` 成功，调用编号 `1c2c27eb462f`，耗时 5.0 秒，生成 41 个 token，日志中 `returned_upstream_model` 为 `qwen3-14b-atc-sft`。问“这架飞机属于重型机吗？”时，回答请用户补充机型参数，没有直接下结论。
- **5 号**：继续按菜单 `id` 选择 `qwen3-14b-atc-sft`，现在得到的是 v1.1。
- **7 号**：复核 12 条追问题的人工判断。如需同一服务对比两版，请求时 `model` 分别填 `qwen3-14b-atc-sft` 与 `qwen3-14b-atc-sft-v1.0`；`qwen3-14b-atc-sft-v1.0` 不在网关菜单中，要直接调用 vLLM 接口。
- 云端 `qwen-plus`：4 号本机配置 `DASHSCOPE_API_KEY` 后调用成功，调用编号 `85a7440bcdb1`，耗时 16.1 秒，生成 712 个 token，日志中 `returned_upstream_model` 为 `qwen-plus`。`deepseek-chat` 尚未用真实密钥验证。云端密钥各自配置在本机，不经仓库传递。
- 已知缺口：服务器网络盘 `/private` 今日列目录、打开文件严重卡顿，环境、模型与输出改放本地盘 `/root/atc`，容器重建后需按训练 README 恢复；`R3-0067` 仍直接作答；回答正误尚未按 3 号评分口径评分。

## Windows x64 验收候选包 · 6 → 7

构建提交 `c3d248bb9b2b`，整合 4 号 `129c71d` 与 5 号 `41e0bd0`。安装文件为 `ATC-Workbench-c3d248bb9b2b-win-x64-setup.exe`，66,316,800 字节。SHA-256 为 `a29a86d47c81b346a6b7a10e806a2f8a089e89e3388444fe33762fa055678e3c`。[安装、复跑与已知条件](../packaging/windows/README.md)

构建机使用安装器完成每用户安装。测试进程的 PATH 只保留 Windows 系统目录。随包自检通过，运行编号 `92e225fe419844439dfa7ba52a01404f`。通过开始菜单快捷方式启动实际 WinForms/WebView2 窗口，使用 mock 查民航法第三十一条并沿关联补查，运行编号 `a07533cdf8c346cdacf47132d990df75`。图谱连线打开了该会话的第三十四条原文，保存的专题在关闭窗口、重启应用后仍可读。关闭后 4196 端口和随包子进程均已释放。

7 号请在无开发工具的 Windows x64 电脑上独立复验，记录 Windows、WebView2 版本、安装包哈希、复跑编号和失败项。实验室基座与 v1.1 的桌面端真实推理留作单独验收项：本次构建机到实验室的私网路由未通，尚未取得模型回答。开启校园 VPN/校内可达链路后，在同一题、同一快照下切换两个模型并核对逐句引用。

## 用户版交接 · 7 号负责校内模型联调

从 `role6/user-facing-workbench` 构建用户版。6 号负责界面与离线流程。7 号负责在校园局域网接通 4 号实验室服务，由 4 号提供访问授权。普通用户在「回答方式」里看到「仅查原文」「通用问答」「空管专业问答」，分别对应 mock、qwen3-14b、qwen3-14b-atc-sft（v1.1）。校内运行条件与日志位置见 [Windows 验收说明](../packaging/windows/README.md)。

7 号先运行安装版，确认两个生成式选项可用，再用同一题先后选择两种方式。核对实际回答、引用原文和网关日志，另测需澄清和依据不足的情况。交回构建提交、安装包哈希、快照、两次运行的模型与调用编号、逐句引用核对及失败项。真实模型验收状态：待 7 号在校内实测。
