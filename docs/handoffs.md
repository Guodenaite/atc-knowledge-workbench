# 交接记录

| 阶段 | 提供方 → 接收方 | 入口或交付物 | 当前状态 |
|---|---|---|---|
| A–B | 2 → 3、5、6、7 | [快照、证据编号与复跑命令](../database/examples/role1_a/README.md) | 已入库，接收方按说明复跑 |
| A | 6 → 2、4、5 | 桌面分支的模拟会话，核对证据编号、模型身份、事件及图谱关系 | 待接口联调 |
| B | 6 → 7 | 桌面安装包、启动步骤和模拟会话 | 待交付及干净机试装 |
| D（联调） | 2 → 3、5、6、7 | [v2 知识库快照、证据清单和复跑命令](../database/snapshots/atc-role1-full-20261208-v2/README.md) | 真实可跑，待接收方复跑 |

交付时填写分支与提交、复跑命令、预期结果和已知缺口。接收方追加测试环境与复跑结果。

## 2 号知识库 v2

- 交付分支为 `role2/database-v2`，数据与说明见 [快照提交 `6278cb1`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/6278cb1d3566dd4c32de4ee66cb9dc4635c57e82)。
- 在 `database/` 运行 `python -B -m atc_kb serve --db snapshots/atc-role1-full-20261208-v2/catalog.sqlite3`。使用快照 `atc-role1-full-20261208-v2`，按说明回查原文和复跑双检索。
- 2 号实测 49 条证据、33 条关联，均可回查。按复跑示例从民航法第三十一条查关联，可取回第三十四条的证据。两套检索的样例查询都以空管规则第六条为首条。
- 当前为联调快照。4 处例外标注待资料组复核，接收方实测结果待补。 [数据出处与核查记录](../database/snapshots/atc-role1-full-20261208-v2/ingest-review.json)
