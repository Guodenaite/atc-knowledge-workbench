# 空管知识库对接接口 v1

1 号提供经过核查的法规资料，2 号整理成可查询的 SQLite 快照。样本标注、问答引用、原文侧栏和图谱连线都用 `snapshot_id` 与 `evidence_id` 回查同一条证据。7 号用固定快照复跑两套检索。

[HTTP OpenAPI](contracts/openapi.json) · [资料包 JSON Schema](contracts/source-bundle.schema.json) · [1 号样例及证据编号表](examples/role1_a/README.md)

完整资料联调使用 [v2 知识库快照](snapshots/atc-role1-full-20261208-v2/README.md)，内含 49 条官网原文证据、33 条关联和双检索复跑命令。

## 三天交接怎么走

| 阶段 | 交付与接收 | 怎样验收 |
| --- | --- | --- |
| **A–B 建库和首批移交** | 1 号交首批带版本与位置的原文并与 2 号确定编号。2 号交证据编号表、SQLite 快照和复跑命令给 3、5、7 号。 | 3 号能凭任一证据编号取回对应版本、原文和位置，并把编号用于样本标注。 |
| **C 查证工具联调** | 2 号给 5 号搜索、查版本、查关系和取原文入口。5、6 号用关系上的支撑证据编号接通原文按钮和图谱连线。 | 5 号能沿条款关系补查，6 号能从回答引用或连线打开相同证据。 |
| **D 冻结与对照** | 2 号给 7 号审核后的知识库快照、内容摘要和两种检索入口。 | 7 号用同一题、同一份原文和相同候选上限独立复跑，核对可答子问的证据覆盖和错版本。 |
| **E–F 候选版与终测** | 2 号根据复现记录修复查询或数据缺陷。涉及编号或数据变更时，交新快照和受影响编号清单。 | 接收方按原复现步骤复验并回报结果。 |

## 先跑通 1 号样例

`atc-role1-a-v1` 来自 1 号 A 阶段工作簿，含两份法规、五条证据和五条有向主题关联。仓库已附这份联调快照及其资料包。 [样例来源与核查说明](examples/role1_a/README.md)

在本接口目录运行，需要 Python 3.11 或更新版本与 Pydantic 2。安装到团队环境时可用 `python -m pip install .`。

```powershell
python -B -m examples.role1_a.replay
python -B -m atc_kb serve --db examples/role1_a/catalog.sqlite3
```

第一条命令复跑检索、版本、原文与关系查询。第二条命令在 `127.0.0.1:8765` 启动 HTTP 服务，保留该窗口，在另一个 PowerShell 窗口执行下文的请求。本机使用 Codex 随附 Python 时，可用 `& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"` 替换命令开头的 `python`。

## A–B 资料怎么导入和编号

资料包使用 UTF-8 JSON，`schema_version` 为 `"1.0"`。联调数据用 `sample`，经资料组确认的正式资料用 `official`。

| 资料记录 | 编号与内容 |
| --- | --- |
| `documents` | `document_id` 标识文件，如 `MHL`，记录题名和检索别名。 |
| `versions` | `version_id` 标识该文件的具体版本，如 `MHL-2025`。记录发布机关、版本名、公布日期、生效日期、核查日期和 `source_url`。 |
| `clauses` | `clause_id` 定位该版本下的条款，如 `MHL-2025-262`。记录条号、适用对象、前置条件和例外。 |
| `evidence` | `evidence_id` 定位可引用的原文，如 `MHL-2025-262-001`。每条收录条款至少有一份证据，可以按段分别编号。 |
| `relations` | 记录已审核关系的编号、类型、起止 `clause_id` 和至少一个支撑 `evidence_id`。 |
| `synonyms` | 可选的查询词扩展表，供结构化检索使用。 |

**同一文件跨版本的同一条号使用不同的证据编号。** 首批沿用 1 号表中的「文件缩写－版本年份－条款号－证据序号」。编号区分大小写。`locator` 至少给出从 1 起的 `page` 或能定位原文的 `paragraph`。原文保留源表字串，未知日期和业务字段填 `null`。

以下命令用同一份资料包重建样例库。把路径换成 1 号审核后的资料包和相应数据库，即可用于正式入库。

```powershell
python -B -m atc_kb validate examples/role1_a/source-bundle.json
python -B -m atc_kb import examples/role1_a/source-bundle.json --db role1-a-rebuilt.sqlite3
```

校验失败时给出字段路径和原因，例如 `/relations/0/evidence_ids/0`。资料包按事务导入，成功后得到整库 `snapshot_id` 和内容摘要 `content_sha256`。同编号、同内容可重复导入。同编号换内容会报 `snapshot_conflict`，修订资料时使用新的快照编号。摘要按校验后 JSON 的紧凑 UTF-8 编码计算 SHA-256，对象的键排序，数组保留顺序。 [输入字段定义](contracts/source-bundle.schema.json)

## C 怎么查证和回到原文

先明确本次使用的 `snapshot_id`，再按需查版本、搜索或沿关系补查。保存引用时记录 `snapshot_id` 和 `evidence_id`。报告、图谱和评测需要固定内容时，再保存 `content_sha256`。

HTTP 前缀为 `/v1/snapshots/{snapshot_id}`。读快照直接返回摘要，其余成功响应包含 `snapshot` 和 `data`。服务启动后可用 `GET /openapi.json` 读取完整定义。

| 查什么 | 方法和相对路径 | 输入与返回 |
| --- | --- | --- |
| 快照 | `GET` 前缀路径 | 返回快照编号、来源类型、内容摘要和记录数量。 |
| 版本 | `GET /versions` | `document` 传文件编号、全称或别名。返回版本、日期和来源链接，按已知生效日期倒序排列。 |
| 候选证据 | `POST /search` | 传 `mode`、查询词 `query`、候选上限 `top_k` 和可选 `filters`。返回实际请求和按序排列的 `hits`，每条包含排序、证据和命中理由。 |
| 短查询 | `POST /lookup` | 传 `query` 和可选的 `top_k`、`document_id`、`version_id`。返回识别出的查询范围、候选证据或待选择的法规与版本。 |
| 原文 | `GET /evidence/{evidence_id}` | 返回与检索命中项相同的证据对象，可直接读取 `original_text`、`locator`、`version.version_id` 和 `version.source_url`。 |
| 批量原文 | `POST /evidence-batch` | 传 `evidence_ids`，一次回查 1 至 100 个编号。`data.items` 返回找到的原文，`data.missing_ids` 列出缺失编号。 |
| 关联条款 | `GET /clauses/{clause_id}/relations` | 按条款编号取一跳关系。`direction` 可选 `outgoing`、`incoming` 或 `both`，默认双向。连线出处从该关系的 `evidence_ids` 回查。 |

### HTTP 调用示例

以下请求用 1 号样例快照 `atc-role1-a-v1` 实测。两个 GET 接口都通过 URL 传参。响应中的 `snapshot` 给出快照信息，`data` 给出查询结果。

#### 版本查询

**输入**

- 路径参数 `snapshot_id` 为 `atc-role1-a-v1`。
- 查询参数 `document` 为 `MHL`，即民航法的文件编号。

```http
GET /v1/snapshots/atc-role1-a-v1/versions?document=MHL
```

**输出**

返回 HTTP 200。以下是 `data` 中的版本数组。

```json
[
  {
    "version_id": "MHL-2025",
    "document_id": "MHL",
    "version_label": "2025年12月27日第十四届全国人大常委会第十九次会议修订",
    "issuer": "全国人大常委会",
    "published_on": "2025-12-27",
    "effective_on": "2026-07-01",
    "checked_on": null,
    "source_url": "https://www.caac.gov.cn/XXGK/XXGK/FLFG/202512/t20251227_229597.html"
  }
]
```

把返回的 `version_id` 填入检索请求的 `filters.version_id`，即可限定到民航法 2025 年修订版。

#### 关联查询

**输入**

- 路径参数 `snapshot_id` 为 `atc-role1-a-v1`，`clause_id` 为 `KGZ-2022-005`，即空管规则第五条。
- 查询参数 `direction` 为 `outgoing`，查从第五条出发的关系。

```http
GET /v1/snapshots/atc-role1-a-v1/clauses/KGZ-2022-005/relations?direction=outgoing
```

**输出**

返回 HTTP 200。以下是 `data` 中的关系数组。

```json
[
  {
    "relation_id": "rel-KGZ-2022-005-KGZ-2022-006",
    "from_clause_id": "KGZ-2022-005",
    "to_clause_id": "KGZ-2022-006",
    "relation_type": "主题关联",
    "evidence_ids": [
      "KGZ-2022-005-001",
      "KGZ-2022-006-001"
    ],
    "review_status": "confirmed"
  },
  {
    "relation_id": "rel-KGZ-2022-005-MHL-2025-086",
    "from_clause_id": "KGZ-2022-005",
    "to_clause_id": "MHL-2025-086",
    "relation_type": "主题关联",
    "evidence_ids": [
      "KGZ-2022-005-001",
      "MHL-2025-086-001"
    ],
    "review_status": "confirmed"
  }
]
```

两个 `to_clause_id` 分别指向空管规则第六条和民航法第八十六条。需要回查原文时，把 `evidence_ids` 中相应编号传给 `GET /evidence/{evidence_id}`。 [样例证据编号](examples/role1_a/README.md#证据编号表)

#### PowerShell 复跑

以下命令用版本查询的返回值限定施行日期检索，再按证据编号回查原文，同时展示第五条的出向关系。

```powershell
$kb = 'http://127.0.0.1:8765/v1/snapshots/atc-role1-a-v1'
$snapshot = Invoke-RestMethod $kb
$pin = @{ 'X-KB-Snapshot-SHA256' = $snapshot.content_sha256 }
$versions = Invoke-RestMethod "$kb/versions?document=MHL" -Headers $pin
$body = @{
    mode = 'structured'
    query = '施行'
    top_k = 3
    filters = @{ version_id = $versions.data[0].version_id }
} | ConvertTo-Json -Depth 4
$hits = Invoke-RestMethod "$kb/search" -Method Post -Headers $pin -ContentType 'application/json; charset=utf-8' -Body $body
$id = $hits.data.hits[0].evidence.evidence_id
(Invoke-RestMethod "$kb/evidence/$id" -Headers $pin).data
(Invoke-RestMethod "$kb/clauses/KGZ-2022-005/relations?direction=outgoing" -Headers $pin).data
```

施行日期证据编号为 `MHL-2025-262-001`。

### Python 调用示例

```python
from atc_kb import KnowledgeBase, SearchFilters, SearchRequest, SQLiteCatalog

kb = KnowledgeBase(SQLiteCatalog("examples/role1_a/catalog.sqlite3"))
snapshot = kb.snapshot("atc-role1-a-v1")
pin = {"expected_sha256": snapshot.content_sha256}
request = SearchRequest(
    mode="structured", query="施行", top_k=3,
    filters=SearchFilters(version_id="MHL-2025"),
)
result = kb.search(snapshot.snapshot_id, request, **pin)
hit, = result.data.hits
proof = kb.evidence(snapshot.snapshot_id, hit.evidence.evidence_id, **pin).data
print(proof.version.version_id, proof.article_no, proof.original_text)
```

导入可调用 `SQLiteCatalog(path).import_source(raw_json)`。`KnowledgeBase` 提供 Python 查询入口，团队后端也可挂载 `atc_kb.http.create_app(kb)`。

### 批量证据回查

接口版本 `1.2.0` 新增 `POST /v1/snapshots/{snapshot_id}/evidence-batch`，Python 入口为 `KnowledgeBase.evidence_batch(snapshot_id, EvidenceBatchRequest(...))`。关联查询返回的多个 `evidence_ids` 可合在一个请求里。

**输入**

传入 1 至 100 个证据编号。示例取自 v2 快照中空管规则第五条的出向关联。

```json
{
  "evidence_ids": ["KGZ-2022-005-001", "KGZ-2022-006-001", "MHL-2025-086-001"]
}
```

**输出**

HTTP 200 返回 `snapshot` 和 `data`。`data.items` 内每项与单条原文接口的 `data` 相同。两组结果都按编号首次出现的顺序返回，同一个编号最多出现一次。编号缺失时列入 `data.missing_ids`，其他证据照常返回。示例得到 3 条证据，`missing_ids` 为空。 [v2 批量回查复跑](examples/role1_v2/README.md#批量回查关联证据)

### 短查询与重号处理

`/lookup` 自接口版本 `1.1.0` 起提供，Python 入口为 `KnowledgeBase.lookup(snapshot_id, LookupRequest(...))`。直接定位条号或按法规名限定关键词时使用它。固定检索模式和显式筛选时使用 `/search`。

**输入**

| 字段 | 约定 |
| --- | --- |
| `query` | 非空字符串，最多 2048 字符。支持「民航法第34条」「第31条」「空管规则 区域管制服务」。法规名来自当前快照登记的标题、别名或文件编号。标题和别名可用书名号括起，法规名与关键词用空格或冒号隔开。 |
| `top_k` | 候选上限。整数 1 至 100，默认 5。 |
| `document_id`、`version_id` | 可选的文件和版本编号，区分大小写。两个限制及查询中识别出的范围同时生效。 |

**输出**

HTTP 200 返回 `snapshot` 和 `data`。`data.request` 记录输入，`data.scope` 给出本次采用的 `document_id`、`version_id`、规范化 `article_no` 和剩余 `keywords`，未用字段为 `null`。

| `data.status` | 返回与处理方式 |
| --- | --- |
| `matched` | `hits` 含 `rank`、`evidence`、`match`。精确条号的匹配依据见 `scope.article_no`，同一版本内的多段证据按编号排序。 |
| `needs_input` | `hits` 为空，`choices` 列出可选的法规和版本。将选中的 `document_id` 或 `version_id` 连同原查询再提交。只需选法规时，版本字段为 `null`。 |
| `no_match` | `hits` 和 `choices` 均为空。指定范围内暂无匹配的入库证据。 |

条号统一处理常见的中文条号、半角或全角数字条号，包括「第34条之一」这类带附号的写法。先核对所有符合条件的文件和版本，再应用 `top_k`。带法规名的关键词输入先限定法规范围，再用剩余关键词按结构化检索规则排序。普通关键词也按结构化规则处理。

[1 号 v2 数据的输入输出、10 条实测对照和关联回查](examples/role1_v2/README.md)

### 两种检索规则和返回状态

- `text` 在条号和原文中做字面匹配。`structured` 还会匹配题名、别名、版本名、对象、条件、例外和已配置的同义词。
- 查询经 Unicode NFKC 和大小写规范化后按空白拆词。候选先按命中的查询词数降序，再按条号及正文中字面命中的词数降序，仍相同时按证据编号升序。`match` 记录命中项。`top_k` 为 1 至 100，默认 5。
- 文本模式需要查询词。结构化模式也可只传筛选条件，各条件同时生效。文件编号、版本编号和条号精确匹配，对象和条件按包含匹配。`related_to_clause_id` 限定一跳邻居。

| 状态 | 返回 | 调用方怎样处理 |
| --- | --- | --- |
| `200` 查询成功，结果为空 | 搜索返回 `data.hits = []`，关联查询返回 `data = []`。短查询查看 `data.status`。 | 5 号可按需选择法规版本、继续补查或记录证据缺口。 |
| `400` 参数或筛选组合无效 | `invalid_request`，字段诊断见 `error.issues`。 | 按字段诊断修正请求。 |
| `404` 快照、文件、证据或起点条款不存在 | `snapshot_not_found`、`document_not_found`、`evidence_not_found` 或 `clause_not_found`。 | 核对编号和使用的快照。 |
| `409` 快照摘要不符或文件名有歧义 | `snapshot_mismatch` 或 `ambiguous_document`。 | 确认快照内容，或从候选中指定文件编号。 |
| `503` 目录无法读取或格式不符 | `storage_unavailable` 或 `invalid_catalog`。 | 核对服务所用的 SQLite 目录。 |

HTTP 错误主体为 `{"error":{"code":"...","message":"...","issues":[]}}`，Python 对应 `KBError`。普通搜索筛选无匹配时按空候选返回。

## D–F 怎么复跑和验收

7 号记录 `snapshot_id`、`content_sha256`、查询词、`top_k`、检索模式和使用的筛选条件。基础对照固定同一批题与同一快照，两次请求只切换 `mode`。样例查询「空管规则 区域管制服务」，两边 `top_k` 都为 3。

| 模式 | 样例返回顺序 | 命中解释 |
| --- | --- | --- |
| `text` | 空管规则第六条 | 正文命中「区域管制服务」。 |
| `structured` | 第六条、第四条、第五条 | 第六条同时命中正文与文件别名，第四、第五条命中文件别名。 |

验收时按编号回查证据，并核对版本和原文是否支持各子问。出现修订时，7 号根据受影响编号清单复验。以下命令用于本地接口验收。

```powershell
python -B -m unittest discover -s tests -v
python -B -m examples.role1_a.replay
```

交接依据为组内《空管知识工作台项目背景与七人执行方案》和《空管知识工作台_七人三天协作流程》。接口参考了检索请求、片段回查和法规版本定位的做法。 [Dify 外部知识接口](https://docs.dify.ai/en/cloud/use-dify/knowledge/external-knowledge-api) · [RAGFlow HTTP API](https://ragflow.io/docs/http_api_reference) · [EUR-Lex ELI 条款规范](https://eur-lex.europa.eu/content/eli-register/ELI-subdivisions-specifications-v2.pdf#page=9)
