# 交接记录

| 阶段 | 提供方 → 接收方 | 入口或交付物 | 当前状态 |
|---|---|---|---|
| A–B | 2 → 3、5、6、7 | [快照、证据编号与复跑命令](../database/examples/role1_a/README.md) | 已入库，接收方按说明复跑 |
| A | 6 → 2、4、5 | 桌面分支的模拟会话，核对证据编号、模型身份、事件及图谱关系 | 待接口联调 |
| B | 6 → 7 | 桌面安装包、启动步骤和模拟会话 | 待交付及干净机试装 |
| D（联调） | 2 → 3、5、6、7 | [v2 知识库快照、证据清单和复跑命令](../database/snapshots/atc-role1-full-20261208-v2/README.md) | 真实可跑，待接收方复跑 |
| D（短查询） | 2 → 5、6、7 | [短查询接口、10 条对照和证据回查演示](../database/examples/role1_v2/README.md) | 真实可跑，待接收方复跑 |
| D（查询效率） | 2 → 5、6、7 | [固定快照的查询效率对照](../database/examples/role1_v2/README.md#同一快照的查询效率) | 真实可跑，待接收方复跑 |
| D（批量回查） | 2 → 5、6、7 | [v1.2 批量原文接口与复跑](../database/examples/role1_v2/README.md#批量回查关联证据) | 真实可跑，待接收方复跑 |
| D（索引与缓存） | 2 → 5、6、7 | [条号索引与重复查询对照](../database/examples/role1_v2/README.md#快照条号索引与查询缓存) | 真实可跑，待接收方复跑 |

交付时填写分支与提交、复跑命令、预期结果和已知缺口。接收方追加测试环境与复跑结果。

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
