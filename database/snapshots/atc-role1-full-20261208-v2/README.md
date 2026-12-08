# 空管知识库快照 v2

快照 `atc-role1-full-20261208-v2` 收录 **两份法规的 49 条证据和 33 条关联**。原有 40 条与新增 9 条均采用同版官网的整条正文。原有证据编号沿用，原来的 12 条节选已补齐。 [民航法 2025 年修订版](https://www.caac.gov.cn/XXGK/XXGK/FLFG/202512/t20251227_229597.html) · [空管规则 2022 年修正版](https://xxgk.mot.gov.cn/2020/gz/202303/t20230329_3783866.html)

| 交接项 | 文件 |
| --- | --- |
| SQLite 数据库 | [catalog.sqlite3](catalog.sqlite3) |
| v1 接口可导入的资料包 | [source-bundle.json](source-bundle.json) |
| 证据出处、正文哈希与验证记录 | [ingest-review.json](ingest-review.json) |

## 新增的证据编号

下表中的单元格来自 1 号工作簿 `Sheet1` 的关联列。空管规则第二百二十五条被两处引用，共补齐 9 条正文和 10 条关联。

| 证据编号 | 官网条号 | 工作簿关联单元格 |
| --- | --- | --- |
| `MHL-2025-034-001` | 第三十四条 | `I13` |
| `KGZ-2022-225-001` | 第二百二十五条 | `I19`、`I40` |
| `KGZ-2022-240-001` | 第二百四十条 | `I20` |
| `KGZ-2022-092-001` | 第九十二条 | `I21` |
| `MHL-2025-202-001` | 第二百零二条 | `I24` |
| `KGZ-2022-031-001` | 第三十一条 | `I30` |
| `MHL-2025-096-001` | 第九十六条 | `I45` |
| `KGZ-2022-142-001` | 第一百四十二条 | `I46` |
| `KGZ-2022-248-001` | 第二百四十八条 | `I47` |

新增条款的适用对象、前置条件与例外字段留空，团队可依据正文补标。关联方向来自工作簿，证据记录中的 `source_url` 和 `locator` 可定位到对应官方版本和条号。核查记录保留 4 个待复核的例外标注。

## 复跑

快照内容摘要为 `df61668446d783f29ab6764ef5ad27e14919d874c62879d2659023b2ab70a95a`。数据库中也可查询 `atc-role1-a-v1` 和 `atc-role1-full-20261208-v1`。v2 的 `dataset_kind` 为 `sample`，用于组内联调。

安装 [v1 知识库接口](../../README.md) 后，在本目录启动服务。

```powershell
python -B -m atc_kb serve --db catalog.sqlite3
```

在另一个 PowerShell 窗口执行以下请求，从民航法第三十一条查到新增的第三十四条，并回查对应原文。

```powershell
$kb = 'http://127.0.0.1:8765/v1/snapshots/atc-role1-full-20261208-v2'
$pin = @{ 'X-KB-Snapshot-SHA256' = 'df61668446d783f29ab6764ef5ad27e14919d874c62879d2659023b2ab70a95a' }
(Invoke-RestMethod "$kb/clauses/MHL-2025-031/relations?direction=outgoing" -Headers $pin).data
(Invoke-RestMethod "$kb/evidence/MHL-2025-034-001" -Headers $pin).data
```

用 JSON 重建新的 SQLite 文件时执行以下命令。

```powershell
python -B -m atc_kb validate source-bundle.json
python -B -m atc_kb import source-bundle.json --db rebuilt.sqlite3
```

实测 49 条原文与位置均可按编号取回，10 条恢复的关联均可查询。两套检索对「空管规则 区域管制服务」的首条命中都是 `KGZ-2022-006-001`。
