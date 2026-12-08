# 交接记录

| 阶段 | 提供方 → 接收方 | 入口或交付物 | 当前状态 |
|---|---|---|---|
| A–B | 2 → 3、5、6、7 | [快照、证据编号与复跑命令](../database/examples/role1_a/README.md) | 已入库，接收方按说明复跑 |
| A | 6 → 2、4、5 | 桌面分支的模拟会话，核对证据编号、模型身份、事件及图谱关系 | 待接口联调 |
| B | 6 → 7 | 桌面安装包、启动步骤和模拟会话 | 待交付及干净机试装 |
| B | 4 → 5、6 | [模型网关、菜单状态与错误格式](../services/models/README.md)，[接口样例](../contracts/models.example.json)；`python -B -m atc_models serve` 后在 `127.0.0.1:8766` 调用 | 模拟可跑：`mock` 可用；云端与服务器模型待配置密钥和隧道后转为真实可跑 |
| D（联调） | 2 → 3、5、6、7 | [v2 知识库快照、证据清单和复跑命令](../database/snapshots/atc-role1-full-20261208-v2/README.md) | 真实可跑，待接收方复跑 |
| D（短查询） | 2 → 5、6、7 | [短查询接口、10 条对照和证据回查演示](../database/examples/role1_v2/README.md) | 真实可跑，待接收方复跑 |
| D（查询效率） | 2 → 5、6、7 | [固定快照的查询效率对照](../database/examples/role1_v2/README.md#同一快照的查询效率) | 真实可跑，待接收方复跑 |
| D（批量回查） | 2 → 5、6、7 | [v1.2 批量原文接口与复跑](../database/examples/role1_v2/README.md#批量回查关联证据) | 真实可跑，待接收方复跑 |
| D（索引与缓存） | 2 → 5、6、7 | [条号索引与重复查询对照](../database/examples/role1_v2/README.md#快照条号索引与查询缓存) | 真实可跑，待接收方复跑 |
| D（训练样本 v1.1） | 3 → 4、5、7 | [v1.1 数据、追问补充与复跑入口](../data/samples/README.md) | 真实可跑：126 条，train 101 / dev 25，train `ask_user` 10 条；待 4 号重新微调 |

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

## 3 号首轮样本交接 · atc-sft-v1.0

基于快照 `atc-role1-full-20261208-v2`。冻结样本共 86 条，训练 61 条、开发 25 条，含 8 组齐证据／缺证据题对。统计分母是快照中的 49 条不同证据，分子按编号去重：作为模型输入提供过 49 条，作为参考答案的正确依据引用过 46 条。具体编号见[质检报告](../data/samples/reports/qc-report.md)。

- **3 号**：当前训练集的 `ask_user` 为 0 条，全部 12 条主动追问样本在开发集。下一版建议新增不同情景组的追问示例到训练集，保留独立开发题，并记录新版本、划分和计数。
- **4 号**：从 `data/samples/data/train.messages.jsonl` 取小批验证训练、保存、重载和推理，交基座、数据与适配器版本。当前 v1.0 可检查追问表现，不能据此宣称训练集提供过追问示范。
- **5 号**：`dev_cases_role5.jsonl` 含 17 个联调用例，其中 4 个来自训练划分。适合演示补查、追问和部分回答。
- **7 号**：按标注规范独立建立终测集。复跑时从 `data/samples/` 依次执行 `python -X utf8 -B tools/build_dataset.py`、`python -X utf8 -B tools/validate_samples.py`、`python -X utf8 -B tools/render_sft.py`。

## 3 号样本 v1.1 · 补训练集追问

针对 v1.0「train `ask_user` 为 0」的缺口，在保留 12 条开发集追问题的前提下，新增 10 个独立情景组的追问示例到训练集，并顺带扩量。

- 新增 40 条：追问 10、单条题 10、跨条款 8、条件例外 4、版本 6、库外 2。总数 **126**（train 101 / dev 25），8 组配对不变。
- 训练集动作分布：answer 62、`ask_user` 10、state_insufficient 25、answer_with_gap 4。10 条追问分布在能见度、尾流、高度表、执勤、酒精、飞行计划、外航、无人机、紧急阶段、版本十个新组，与开发集题目不重叠。
- 复跑：在 `data/samples/` 执行同样的三条命令。预期 `126 条（train 101 / dev 25）`、质检 0 错误、输入证据覆盖 49/49、参考答案引用覆盖 48/49。
- **4 号**：用 `data/train.messages.jsonl` 重新微调，交付里记录数据版本 `atc-sft-v1.1`。v1.0 训练的模型没有追问示范，不能用于追问能力对比。
- **5 号**：`dev_cases_role5.jsonl` 仍为 17 条，不受影响。
- **7 号**：终测仍独立保管；可用 v1.1 对比“补追问数据前后”的追问率、误答率与证据支持率。
