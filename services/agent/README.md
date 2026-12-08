# 5 号会话接口

当前服务支持首轮查证、一次定向补查、逐子问引用和图谱草案。LangGraph 在把材料传给模型前批量回查原文，再根据证据缺口决定是否补查。6 号的静态预览可继续使用[会话回放样例](examples/session.example.json)。该样例使用旧快照 `atc-role1-a-v1` 的实测原文。

## 启动和试用

先按 2 号说明启动 [v2 知识库](https://github.com/Guodenaite/atc-knowledge-workbench/blob/2a460f6bdc3fc75b7b1087a9c31037ffa9a496b6/database/snapshots/atc-role1-full-20261208-v2/README.md)，按 4 号说明启动[模型网关](https://github.com/Guodenaite/atc-knowledge-workbench/blob/d486cfd10eb3fda446848ff95d756a74c0a8edaa/services/models/README.md)。默认地址分别为 `http://127.0.0.1:8765` 和 `http://127.0.0.1:8766`。启动 Agent 前可用环境变量 `ATC_KB_URL` 和 `ATC_MODELS_URL` 覆盖。

在 5 号目录的 PowerShell 中启动 Agent。

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8767
```

保持服务运行，在另一个 PowerShell 窗口进入本目录后发送[示例请求](examples/chat.request.json)。

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8767/v1/agent/chat -Method Post -ContentType 'application/json; charset=utf-8' -InFile .\examples\chat.request.json
```

每次请求按问号或换行识别子问，再从自然问句提取短查询。优先调用 2 号的 `/lookup` 和 `/evidence-batch`，与旧版服务联调时分别回退到 `/search` 和单条原文回查。检索和回查使用同一快照与摘要。模型的引用只能用对应子问已经回查的编号。

用 `mock` 模型时，返回真实检索和已回查的候选原文，状态显示为证据不足并提示结论待真实模型验证。真实网关模型需给出结构化回答。请求字段有误返回 HTTP 422，引用核对失败或模型响应格式有误时返回对应的上游错误。错误包含 `error.code`、`error.message` 和 `error.issues`。

## 复跑两种模式

- `enable_followup=false` 只执行首轮查证。
- `enable_followup=true` 允许在一次会话中选一个有证据缺口的子问，补查一条关联路径、法规版本或一个改写后的查询。缺少用户掌握的条件时返回 `needs_input`。补查后仍缺证据返回 `insufficient`，其余子问保留首轮结果。
- 对照题用「民航法第31条及其关联条款分别有什么规定？」。固定快照和模型，只切换开关。开启时应新增 `MHL-2025-034-001`，并在同次会话中显示关联边和出处。

三个服务启动后，在本目录运行以下命令。脚本用 4 号 mock 网关验证两种模式、补查预算、版本补查、重号追问和图谱回指，并保存可交给 6、7 号复跑的 JSON。

```powershell
python -X utf8 -B examples/replay_followup.py --output-dir .\demo-sessions
```

## 联网补查官方规章

`POST /v1/agent/public-search` 是按需调用的独立入口。它使用[交通运输部规章库](https://xxgk.mot.gov.cn/2020/gz/)的公开标题检索表单，再打开匹配的官方正文页。输入缺少的法规名称或标题关键词。需要精确定位时，提交整数 `article_number`。省略条号时返回已读取正文的第一条选段。`limit` 为 1–3，默认 2。这个入口只需要 Agent 和可直连官方 HTTPS 站点的网络。

启动 Agent 后，在此目录发送[示例请求](examples/public-search.request.json)。

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8767/v1/agent/public-search -Method Post -ContentType 'application/json; charset=utf-8' -InFile .\examples\public-search.request.json
```

- `found` 表示至少一个结果含可核对的正文片段。示例预期返回《民用航空空中交通管制员执照管理规则》第二条、官方链接、页面公开日期和版本说明。`excerpt_truncated` 标记截断的长摘录。
- `links_only` 表示只得到官方链接，适用于目标条号缺失、详情超时、正文以附件形式发布等场景。`no_match` 表示规章库当前检索结果中没有匹配。检索入口不可用和超时分别返回 HTTP 502 和 504。
- 接收端可独立展示 `source=public_web` 和 `fetched_at`。库内会话继续由 `/v1/agent/chat` 提供。规章库覆盖其公开检索范围，旧版、历史公告和其他机关文件需按原发布渠道查找。联网结果可供人工核对，正式入库沿用 1、2 号的审核流程。

离线复跑接口边界用例见 `python -X utf8 -B -m unittest discover -s tests -v`。

## 给 7 号的同题对照

在本目录启动知识库、网关和 Agent 后运行以下命令。首轮直接作答、沿关联补查和补查后仍缺证据各取一题。每题只切换 `enable_followup`，请求保持同一快照与模型。默认使用 `mock` 验证首轮证据和补查流程。要核对真实作答，将 `--model` 改为网关中确实调用可用的模型 ID。

```powershell
$atcComparisonDir = Join-Path $env:TEMP 'atc-role5-compare-mock'
python -X utf8 -B examples/compare_followup.py --model mock --output-dir $atcComparisonDir
```

脚本生成 `comparison.csv`、`comparison.json` 和六份原始请求及会话。增加 `--gateway-log <日志文件>` 可将每次会话的 `call_id` 对到实际模型版本与调用耗时。复跑时记录 `git rev-parse HEAD`、快照摘要和网关模型版本。三道题是联调样例，独立终测集由 7 号保管。

- `kb_requests` 统计向知识库发出的 HTTP 请求，包含读取快照、条款检索、关系查询和原文回查。
- `model_calls` 统计网关生成请求。模型菜单读取单列在 `gateway_requests` 总数中。
- `elapsed_ms` 是 Agent 处理单次会话的耗时，`client_elapsed_ms` 是脚本测得的往返耗时。单次复跑的时间仅用于定位开销。

## 与 4、6 号核对的字段

| 部分 | 建议约定 |
|---|---|
| 请求 | `question`、`selected_model`、`snapshot_id` 必填，`enable_followup` 默认为 `false`。 |
| 模型 | 5 号发给网关的是 `model`。会话同时保存 `selected_model` 与网关返回的 `actual_model`。菜单以 4 号的 `status == "available"` 转为 6 号的 `available: true`，其余状态转为 `false`。 |
| 子问 | `answers` 中的每项包含 `subquestion`、`status`、`text`、`evidence_ids`。状态继续使用 `supported`、`needs_input`、`insufficient`。 |
| 事件和引用 | `events` 按 `seq` 排列。回答、查证事件、图谱连线的 `evidence_ids` 均回指会话的 `evidence`。 |
| 补查计数 | `followup_count` 为本次会话实际补查的轮数，当前取值为 0 或 1。 |
| 评测字段 | 实时响应包含 `metrics`。模型调用事件附 `call_id` 和 `latency_ms`，旧版静态回放样例可以省略这些评测字段。 |
| 快照 | 整次会话使用同一个 `snapshot_id`。另外保留 `content_sha256`，供固定快照与后续复跑使用。 |
| 图谱 | `graph.nodes` 提供法规版本和条款节点，`graph.edges` 提供包含关系或知识库记录的关联。关联保留知识库审核状态，连线绑定同次回查的原文。 |

6 号可以在本地预览副本中，用这里的静态会话样例或 Agent 的实时输出替换预览读取的 `contracts/session.example.json`。点「运行示例」，再点相应引用，侧栏应显示法规、版本、定位和原文。

模型字段使用 [4 号模型契约](../../contracts/models.example.json) 和 [6 号会话样例](../../contracts/session.example.json)。阅读台在「问问题」中通过同源预览服务转发给 `POST /v1/agent/chat`。在阅读台可以切换模型和补查开关，再从分项答案或关系连线进入同一次会话的原文。启动四个进程的步骤见[仓库 README](../../README.md#运行引文阅读台)。
