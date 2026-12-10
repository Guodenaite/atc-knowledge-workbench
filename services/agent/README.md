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

每次请求按问号或换行识别子问，保留原问题供模型理解，再提取短查询。比如「请查阅空管规则，指出哪条正文提到区域管制服务？」首查为「空管规则 区域管制服务」。带「2022 年修正版」等明确限定时先查版本，再以对应版本检索。优先调用 2 号的 `/lookup` 和 `/evidence-batch`，与旧版服务联调时分别回退到 `/search` 和单条原文回查。整次查证固定快照和摘要。每条首查事件含 `subquestion_index`、`original_question` 和 `query`，编号从 1 开始。

独立的条号可出现在上下文中，例如「手写记录只留了第３１条。这条是哪份文件里的？」。系统提取目标条号，沿用问句给出的法规和版本范围。长中文主题问句使用有上限的关键词和短片段查询，原问继续用于作答。首查事件同时提供知识库已解析的 `document_id` 与显式的 `version_id`（有值时）。

## 续查一个需要选择法规的子问

例如向 `POST /v1/agent/chat` 发送「第31条？」。这个子问会返回 `needs_input`，其 `clarification` 包含子问序号和来自知识库的 `choices`。收到用户选择后，向 `POST /v1/agent/clarify` 提交原子问、选择和原快照摘要。

```powershell
$atcUrl = "http://127.0.0.1:8767/v1/agent"
$atcHeaders = @{ Method = "Post"; ContentType = "application/json; charset=utf-8" }
$atcQuestion = @{ question = "第31条？"; selected_model = "mock"; snapshot_id = "atc-role1-full-20261208-v2" }
$atcOriginal = Invoke-RestMethod "$atcUrl/chat" @atcHeaders -Body ($atcQuestion | ConvertTo-Json)
$atcItem = $atcOriginal.answers[0]
$atcChoice = $atcItem.clarification.choices | Where-Object document_id -EQ "MHL"
$atcSelection = @{
    question = $atcItem.subquestion
    selected_model = $atcOriginal.selected_model
    snapshot_id = $atcOriginal.snapshot_id
    content_sha256 = $atcOriginal.content_sha256
    previous_run_id = $atcOriginal.run_id
    subquestion_index = $atcItem.clarification.subquestion_index
    document_id = $atcChoice.document_id
    version_id = $atcChoice.version_id
}
Invoke-RestMethod "$atcUrl/clarify" @atcHeaders -Body ($atcSelection | ConvertTo-Json)
```

续查只返回目标子问的新会话，`resumed_from` 供界面把它挂到旧会话的对应子问下。原会话的其他子问由调用方保留。服务会重新核对候选和快照。无效选项返回 422，摘要不一致返回 409。`needs_input` 可以带已回查的参考证据，界面据此展示待用户补充的条件和可查的原文。

用 `mock` 模型时，返回真实检索和已回查的候选原文，状态显示为证据不足并提示结论待真实模型验证。真实网关模型需给出结构化回答。请求字段有误返回 HTTP 422，引用核对失败或模型响应格式有误时返回对应的上游错误。错误包含 `error.code`、`error.message` 和 `error.issues`。

## 复跑两种模式

- `enable_followup=false` 只执行首轮检索并回查原文。首查已获得两端条款的原文时，两种模式都会核对知识库已有的关系，使用同一套作答标准。
- `enable_followup=true` 允许在一次会话中选一个有证据缺口的子问，补查一条关联路径、法规版本或一个改写后的查询。缺少用户掌握的条件时返回 `needs_input`。补查后仍缺证据返回 `insufficient`，其余子问保留首轮结果。
- 首查尽量保留「应急预案」「空中交通服务」等可在条文中直接匹配的词。法规主题首查无结果，或候选只命中「规定」等通用词时，Agent 可生成不同的较短查询，继续使用已锁定的法规和版本。已指定的精确条号找不到时保持条号范围。通用词候选在事件中仍可查看，作答需要更具体的原文依据。
- 「划设空域时」按「划设」「空域」查询，施行日期问题使用「施行」并保留已指明的版本。只命中「因素」等泛词的候选可触发补查。「应急准备」找不到时可缩为「应急」。没有合适的替换词时，保留「区域管制服务」等完整术语，避免因拆散术语产生无关候选。
- `followup_decision` 记录每个子问的 `reason` 和 `decision`（执行、预算分给其他子问或跳过）。首查弱匹配触发补查时，原因是 `weak_initial_lookup`。`follow_up` 记录实际检索和新增证据。
- 对照题用「民航法第31条及其关联条款分别有什么规定？」。固定快照和模型，只切换开关。开启时应新增 `MHL-2025-034-001`，并在同次会话中显示关联边和出处。

三个服务启动后，在本目录运行以下命令。脚本用 4 号 mock 网关验证两种模式、补查预算、版本范围、重号续查、自然语言检索和图谱回指。输出目录含可供 6、7 号查看的会话与续查请求。定向单元测试覆盖同一批关联证据在两种模式下都能作答，以及带引用追问时保留其他子问的结论。

```powershell
python -X utf8 -B examples/replay_followup.py --output-dir .\demo-sessions
python -X utf8 -B -m unittest discover -s tests -v
```

## 给 7 号的同题对照

在本目录启动知识库、网关和 Agent 后运行以下命令。首轮直接作答、沿关联补查和补查后仍缺证据各取一题。每题只切换 `enable_followup`，请求保持同一快照与模型。默认使用 `mock` 验证首轮证据和补查流程。要核对真实作答，将 `--model` 改为网关中确实调用可用的模型 ID。

```powershell
$atcComparisonDir = Join-Path $env:TEMP 'atc-role5-compare-mock'
python -X utf8 -B examples/compare_followup.py --model mock --output-dir $atcComparisonDir
```

脚本生成 `comparison.csv`、`comparison.json` 和六份原始请求及会话。增加 `--gateway-log <日志文件>` 可将每次会话的 `call_id` 对到实际模型版本与调用耗时。复跑时记录 `git rev-parse HEAD`、快照摘要和网关模型版本。三道题是联调样例，独立终测集由 7 号保管。

确认实验室隧道和网关就绪后，分别用 `--model qwen3-14b` 和 `--model qwen3-14b-atc-sft` 执行同题对照，输出到两个目录。再用两个模型各发一道缺条件题，核对是否返回 `needs_input`。记录调用编号、适配器版本、引用和耗时。格式错误单列为 `invalid_model_answer`，和引用或结论问题分别记录。正式评分保留对原文适用范围、条件和例外的人工核查。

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
