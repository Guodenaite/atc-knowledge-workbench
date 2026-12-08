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
