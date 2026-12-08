# 短查询与证据回查演示

用 1 号的 `atc-role1-full-20261208-v2` 快照复跑。固定数据、输入和 `top_k=3`，对比现有 `/search` 的结构化检索与新增 `/lookup`。 [快照及来源](../../snapshots/atc-role1-full-20261208-v2/README.md)

## 10 条实测对照

候选数为本次接口返回数，最多 3 条。

| 输入 | `/search` 首条证据与候选数 | `/lookup` 结果 |
| --- | --- | --- |
| 民航法第34条 | 0 条 | `MHL-2025-034-001`，1 条 |
| 民航法 第三十一条 | `MHL-2025-031-001`，3 条 | `MHL-2025-031-001`，1 条 |
| 《中华人民共和国民用航空法》第８６条 | 0 条 | `MHL-2025-086-001`，1 条 |
| 空管规则第225条 | 0 条 | `KGZ-2022-225-001`，1 条 |
| 空管规则 第六条 | `KGZ-2022-006-001`，3 条 | `KGZ-2022-006-001`，1 条 |
| 第31条 | 0 条 | `needs_input`，可选空管规则或民航法 |
| 第七十九条 | `KGZ-2022-079-001`，2 条 | `needs_input`，可选空管规则或民航法 |
| 民航法第999条 | 0 条 | `no_match`，民航法范围内无入库证据 |
| 空管规则 区域管制服务 | `KGZ-2022-006-001`，3 条 | `KGZ-2022-006-001`，1 条 |
| 民航法 区域管制服务 | `KGZ-2022-006-001`，3 条 | `no_match`，民航法范围内无匹配证据 |

在 `database/` 目录复跑。脚本校验每条候选、重号选项和关联证据，并输出 JSON。

```powershell
python -X utf8 -B -m examples.role1_v2.replay
```

## 短查询输入与输出

**输入**

向 `POST /v1/snapshots/atc-role1-full-20261208-v2/lookup` 提交 JSON。

```json
{
  "query": "民航法第34条",
  "top_k": 3
}
```

**输出**

HTTP 200。`data.status` 为 `matched`，`data.scope` 如下。

```json
{
  "document_id": "MHL",
  "version_id": "MHL-2025",
  "article_no": "第三十四条",
  "keywords": null
}
```

`data.hits[0].evidence` 的编号是 `MHL-2025-034-001`，并带有 `original_text`、`locator` 和 `version.source_url`。只输入「第31条」时，`data.status` 为 `needs_input`，`data.choices` 给出 `KGZ / KGZ-2022` 和 `MHL / MHL-2025`，`hits` 为空。选择民航法后，重发 `{"query":"第31条","document_id":"MHL"}`，得到 `MHL-2025-031-001`。 [字段定义](../../README.md#短查询与重号处理)

## 同一快照的查询效率

统计 Windows 本机 Python 接口的耗时中位数。v1.1 基线与优化版固定同一份 v2 SQLite 快照。预热后交替测量两个版本，每个版本每个场景执行 80 次。11 个场景的完整返回逐项一致。 [基线提交 `eaf5119`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/eaf51196c711fe3e637c273870cb04d651f01cbe)

| 场景 | SQLite 连接数 | 构造的候选证据数 | 耗时中位数 |
| --- | --- | --- | --- |
| 民航法第34条 | 3 → 1 | 23 → 1 | 9.70 → 4.30 ms |
| 第31条，候选上限设为 1 | 3 → 1 | 49 → 2 | 11.09 → 4.44 ms |
| 查民航法第 31 条的邻接条款 | 3 → 1 | 49 → 1 | 10.34 → 3.65 ms |
| 空管规则 区域管制服务 | 4 → 1 | 26 → 26 | 13.37 → 6.81 ms |

查询复用一次只读连接。SQLite 先按版本、条号或关联范围选出条款，再读取候选证据。第 31 条的两份候选来自不同法规，重号判断使用完整候选。

v1.2 在一次排序中复用相同元数据的规范化结果，排出 `top_k` 后才组装完整证据。实测「空管规则 区域管制服务」仍返回 `KGZ-2022-006-001`，检索规范化调用从 190 次降到 69 次，完整证据组装从 26 条降到 1 条。同机各测 80 次，Python 接口耗时中位数从 7.51 ms 降到 7.12 ms。 [v1.1 对照基线](https://github.com/Guodenaite/atc-knowledge-workbench/commit/22350926e7947b2089964ae18a19d897eccd6677)

### 快照条号索引与查询缓存

第一次按条号查快照时建立内存索引，按快照摘要保留最近使用的 8 份索引。两种检索入口各缓存最近使用的 64 个结果，按快照摘要和完整请求区分，并在每次取结果前校验快照。

同一台 Windows 机器、同一份 v2 快照，每个版本每个场景交替测 80 次。热索引测试每次换条号查询的空格写法，以触发索引查询。 [v1.2 对照基线](https://github.com/Guodenaite/atc-knowledge-workbench/commit/1d9db8fb3e4337fd58e9790412330c3770add6e5)

| 场景 | 规范化调用数 | Python 接口耗时中位数 |
| --- | ---: | ---: |
| 首次按「第31条」查快照，包含建索引 | 条号 49 → 46 | 4.77 → 5.64 ms |
| 索引建好后，换写法查「第31条」 | 条号 49 → 0 | 3.84 → 3.78 ms |
| 重复查「空管规则 区域管制服务」 | 关键词检索 69 → 0 | 5.65 → 2.38 ms |

「第31条」仍列出民航法和空管规则供选择。20 条短查询与结构化检索的完整返回和基线逐项一致。

## 现场演示关联回查

**输入「民航法第31条」 → 查出向关联 → 回查第三十四条 → 打开官文。**

第三十一条的证据编号为 `MHL-2025-031-001`，关联目标为 `MHL-2025-034`。从关系给出的 `evidence_ids` 取回 `MHL-2025-034-001` 后，界面可展示 **2025 年修订版、第二章第三节第三十四条、整条正文**，并提供官网入口。 [民航局原文](https://www.caac.gov.cn/XXGK/XXGK/FLFG/202512/t20251227_229597.html)

在 `database/` 目录启动 HTTP 服务。

```powershell
python -B -m atc_kb serve --db snapshots/atc-role1-full-20261208-v2/catalog.sqlite3
```

在另一个 PowerShell 窗口执行以下请求。三次查证都固定同一快照摘要。

```powershell
$kb = 'http://127.0.0.1:8765/v1/snapshots/atc-role1-full-20261208-v2'
$pin = @{ 'X-KB-Snapshot-SHA256' = 'df61668446d783f29ab6764ef5ad27e14919d874c62879d2659023b2ab70a95a' }
$body = @{ query = '民航法第31条' } | ConvertTo-Json
$start = Invoke-RestMethod "$kb/lookup" -Method Post -Headers $pin -ContentType 'application/json; charset=utf-8' -Body $body
$clause = $start.data.hits[0].evidence.clause_id
$links = (Invoke-RestMethod "$kb/clauses/$clause/relations?direction=outgoing" -Headers $pin).data
$link = $links | Where-Object to_clause_id -EQ 'MHL-2025-034'
$link.evidence_ids | ForEach-Object {
    (Invoke-RestMethod "$kb/evidence/$_" -Headers $pin).data
} | Where-Object clause_id -EQ $link.to_clause_id | ConvertTo-Json -Depth 6
```

## 批量回查关联证据

沿用上面的 `$kb` 和 `$pin`，先取空管规则第五条的出向关联，然后一次取回 3 条原文。`data.items` 中分别对应空管规则第五条、第六条和民航法第八十六条，`data.missing_ids` 为空。

```powershell
$links = (Invoke-RestMethod "$kb/clauses/KGZ-2022-005/relations?direction=outgoing" -Headers $pin).data
$ids = @($links | ForEach-Object { $_.evidence_ids })
$body = @{ evidence_ids = $ids } | ConvertTo-Json
$batch = Invoke-RestMethod "$kb/evidence-batch" -Method Post -Headers $pin -ContentType 'application/json; charset=utf-8' -Body $body
$batch.data.items | Select-Object evidence_id, article_no, locator, version
```

`python -X utf8 -B -m examples.role1_v2.replay` 会核对这 3 条完整证据与逐条回查结果一致。
