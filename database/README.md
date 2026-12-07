# 空管知识库对接接口 v1

知识库提供导入校验、候选证据检索、版本查询、原文回查和条款关系查询。Python 模块和 HTTP 使用同一份字段定义、查询语义与错误码。

## 交接入口

| 调用方 | 交接面 | 交付方式 |
| --- | --- | --- |
| 1 号资料组 | 文件、版本、条款、原文证据和审核后的关系 | [资料包 JSON Schema](contracts/source-bundle.schema.json)、[A 阶段对接样例](examples/role1_a/README.md)、校验与导入命令 |
| 3 号样本组 | 在指定快照中按证据编号查原文 | `KnowledgeBase.evidence()` 或 HTTP 证据接口 |
| 5 号 Agent | 查候选、查版本、取原文、查关联关系 | [OpenAPI](contracts/openapi.json) 或下文 Python 接口 |
| 7 号评测 | 固定快照、模式、查询和候选上限 | 查询快照摘要、传入预期 SHA-256、调用两个检索模式 |

## 资料包与快照

资料包是 UTF-8 JSON，`schema_version` 为 `"1.0"`。`dataset_kind` 使用 `sample` 或 `official`，由资料方提供。

| 记录 | 关键字段和引用 |
| --- | --- |
| `documents` | `document_id`、题名、别名 |
| `versions` | `version_id` 引用文件，包含版本名、发布机关、公布日期、生效日期、核查日期及来源链接 |
| `clauses` | `clause_id` 引用具体版本，包含原始条号、适用对象、条件与例外 |
| `evidence` | `evidence_id` 引用条款，保留原文字面和 `locator`。每条收录条款至少有一份证据，可以分别保留多个段落 |
| `relations` | `relation_id`、起止条款编号、关系类型和至少一个支撑证据编号。关系来自已审核记录 |
| `synonyms` | 可选。每条映射由一个查询词和一个扩展词组成，仅结构化检索使用 |

编号区分大小写，使用 Schema 定义的路径安全字符。文件、版本、条款和证据各自编号。**不同版本的同一条号有不同的证据编号**。引用时保存 `snapshot_id` 和 `evidence_id`，需要核对数据内容时同时保存 `content_sha256`。原文保留原始空格与换行。`locator.page` 是从 1 起的页码，HTML 或按款定位的记录可填 `locator.paragraph`，两者至少填一个。未知的日期和业务字段使用 `null`。

校验错误包含 JSON Pointer、错误码和原因，例如 `/relations/0/evidence_ids/0`。导入在 SQLite 事务内创建整份快照。同一编号、同一内容可重复导入并获得相同摘要。同一编号提交不同内容会报 `snapshot_conflict`。摘要由校验后的 JSON 按键排序并以紧凑 UTF-8 编码计算 SHA-256，数组顺序保留。资料真实性和适用性由 1 号审核。

## 启动和调用

需要 Python 3.11 或更新版本，以及 Pydantic 2。可以在本目录运行，也可用 `python -m pip install .` 安装到团队后端的 Python 环境。默认服务地址为 `127.0.0.1:8765`。

```powershell
python -B -m examples.role1_a.replay
python -B -m atc_kb serve --db examples/role1_a/catalog.sqlite3
```

本机若使用 Codex 随附的运行时，可在以上命令里用 `& $kbPython` 调用它。

```powershell
$kbPython = "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
```

### HTTP

下表路径均以 `/v1/snapshots/{snapshot_id}` 开头。查快照直接返回摘要。其余成功返回统一为 `{"snapshot": {...}, "data": ...}`。`GET /openapi.json` 可读取与运行代码同源的接口定义。

| 方法和相对路径 | 请求 | `data` |
| --- | --- | --- |
| `GET` 快照根路径 | 快照编号 | 响应主体为摘要，含来源类型、摘要哈希和各类记录数量 |
| `POST /search` | JSON 含 `mode`、`query`、`top_k` 和可选 `filters` | 实际执行的请求和按序排列的 `hits`，每条包含 `rank`、`evidence` 和 `match` |
| `GET /versions` | `document` 为文件编号、全称或别名 | 版本数组。按生效日期倒序，未知日期排在已知日期之后 |
| `GET /evidence/{evidence_id}` | 证据编号 | 与检索命中项内相同的证据对象，含条号、原文、定位、文件、版本和来源链接 |
| `GET /clauses/{clause_id}/relations` | 可传 `direction=outgoing`、`incoming` 或 `both` | 一跳关系数组，带起止条款编号和 `evidence_ids`。默认双向 |

```powershell
$kb = 'http://127.0.0.1:8765/v1/snapshots/atc-role1-a-v1'
$snapshot = Invoke-RestMethod $kb
$pin = @{ 'X-KB-Snapshot-SHA256' = $snapshot.content_sha256 }
$body = @{ mode = 'structured'; query = '空管规则 区域管制服务'; top_k = 3 } | ConvertTo-Json
$result = Invoke-RestMethod "$kb/search" -Method Post -Headers $pin -ContentType 'application/json; charset=utf-8' -Body $body
$evidenceId = $result.data.hits[0].evidence.evidence_id
Invoke-RestMethod "$kb/evidence/$evidenceId" -Headers $pin
```

### Python

```python
from atc_kb import KnowledgeBase, SearchFilters, SearchRequest, SQLiteCatalog

kb = KnowledgeBase(SQLiteCatalog("examples/role1_a/catalog.sqlite3"))
snapshot = kb.snapshot("atc-role1-a-v1")
result = kb.search(
    snapshot.snapshot_id,
    SearchRequest(
        mode="structured", query="施行", top_k=3,
        filters=SearchFilters(version_id="MHL-2025"),
    ),
    expected_sha256=snapshot.content_sha256,
)
for hit in result.data.hits:
    proof = kb.evidence(snapshot.snapshot_id, hit.evidence.evidence_id)
    print(proof.data.version.version_id, proof.data.article_no, proof.data.original_text)
```

入库可直接用 `SQLiteCatalog(path).import_source(raw_json)`。主程序通过 `KnowledgeBase` 调用业务逻辑，或通过 `atc_kb.http.create_app(kb)` 挂载 HTTP 适配层。

## 检索与失败分支

- `text` 对条号和原文做字面匹配。 `structured` 同时检查题名、别名、版本名、对象、条件、例外及已配置的同义词。
- 查询按空格拆词并做 Unicode NFKC 与大小写规范化。候选命中任一词即可进入排序，依次按命中查询词数、原文字面命中词数倒序，再按证据编号升序。返回的 `match` 给出字面词、元数据词及实际命中的同义词映射。
- 结构化筛选条件取交集。文件编号、版本编号和条号精确匹配，对象和条件做字面包含。`related_to_clause_id` 取指定条款的一跳邻居。结构化检索可只传筛选条件。 `top_k` 范围为 1 到 100，默认 5。
- 版本查询优先匹配文件编号。文件名或别名有歧义时返回候选文件编号。调用方用已查到的 `version_id` 指定版本。

| 情况 | HTTP | 返回内容或错误码 |
| --- | --- | --- |
| 搜索无命中 | 200 | `data.hits: []` |
| 已有条款无关联 | 200 | `data: []` |
| 参数、模式或筛选组合无效 | 400 | `invalid_request`，字段诊断见 `error.issues` |
| 指定的快照、文件、证据或关系查询的起点不存在 | 404 | `snapshot_not_found`、`document_not_found`、`evidence_not_found` 或 `clause_not_found` |
| 预期快照摘要不同或文件名有歧义 | 409 | `snapshot_mismatch` 或 `ambiguous_document` |
| 目录无法读取或目录格式不符 | 503 | `storage_unavailable` 或 `invalid_catalog` |

所有 HTTP 错误使用 `{"error": {"code": "...", "message": "...", "issues": []}}`。Python 抛出带同一错误体的 `KBError`。搜索使用的文件、版本等普通筛选无匹配时返回空候选。

## 验收

```powershell
python -B -m unittest discover -s tests -v
```

同一快照在两套检索间复跑并检查排序。抽取任一命中证据后按编号回查，核对两个结果中的原文、位置和版本一致。图谱关系的支撑编号采用相同方式回查。测试还覆盖资料包校验、事务回滚、快照固定和 HTTP 错误分支。

接口参照了固定的检索请求、带来源编号的结果和法规版本定位。 [Dify 外部知识接口](https://docs.dify.ai/en/cloud/use-dify/knowledge/external-knowledge-api) · [RAGFlow HTTP API](https://ragflow.io/docs/http_api_reference) · [EUR-Lex ELI 条款规范](https://eur-lex.europa.eu/content/eli-register/ELI-subdivisions-specifications-v2.pdf#page=9)
