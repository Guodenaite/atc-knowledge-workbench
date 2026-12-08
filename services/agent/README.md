# 5 号会话接口

当前服务支持首轮查证、逐子问作答和原文回查。LangGraph 依次执行检索、调用模型网关、校验引用与组装会话。6 号原来的静态预览可继续使用独立的[会话回放样例](examples/session.example.json)。该样例使用旧快照 `atc-role1-a-v1` 的实测原文。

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

每次请求按问号或换行识别子问，再从自然问句提取短查询。优先调用 2 号的 `/lookup`。旧版服务缺少该入口时使用 `/search`。检索与原文回查使用同一快照和摘要。模型产生的引用只能使用对应子问的候选编号。

用 `mock` 模型时，返回真实检索和已回查的候选原文，状态显示为证据不足并提示结论待真实模型验证。真实网关模型需给出结构化回答。请求字段有误返回 HTTP 422，引用核对失败或模型响应格式有误时返回对应的上游错误。错误包含 `error.code`、`error.message` 和 `error.issues`。

本阶段保持 `enable_followup=false`。传入 `true` 会返回 HTTP 501 和 `followup_not_enabled`。实时会话中的图谱数组暂为空，供下一步填入图谱草案。

## 与 4、6 号核对的字段

| 部分 | 建议约定 |
|---|---|
| 请求 | `question`、`selected_model`、`snapshot_id` 必填，`enable_followup` 默认为 `false`。 |
| 模型 | 5 号发给网关的是 `model`。会话同时保存 `selected_model` 与网关返回的 `actual_model`。菜单以 4 号的 `status == "available"` 转为 6 号的 `available: true`，其余状态转为 `false`。 |
| 子问 | `answers` 中的每项包含 `subquestion`、`status`、`text`、`evidence_ids`。状态继续使用 `supported`、`needs_input`、`insufficient`。 |
| 事件和引用 | `events` 按 `seq` 排列。回答、查证事件、图谱连线的 `evidence_ids` 均回指会话的 `evidence`。 |
| 快照 | 整次会话使用同一个 `snapshot_id`。另外保留 `content_sha256`，供固定快照与后续复跑使用。 |
| 图谱 | `graph.nodes` 提供节点，`graph.edges` 提供关系和对应证据。已确认边标记 `confirmed`，待复核边标记 `pending`。 |

6 号可以在本地预览副本中，用这里的静态会话样例或 Agent 的实时输出替换预览读取的 `contracts/session.example.json`。点「运行示例」，再点相应引用，侧栏应显示法规、版本、定位和原文。

模型字段已按仓库中 4 号的 [模型契约样例](https://github.com/Guodenaite/atc-knowledge-workbench/blob/d486cfd10eb3fda446848ff95d756a74c0a8edaa/contracts/models.example.json) 和 6 号的 [会话样例](https://github.com/Guodenaite/atc-knowledge-workbench/blob/7fd9898dd7c64829a2b1994da49ef0e8aa1f57bc/contracts/session.example.json) 核对。正式联调前与 6 号确认实际请求地址、会话字段和错误展示。浏览器预览从另一端口发起 POST 时，根据预览地址配置 CORS 或由预览服务转发。
