# Agent 集成交付

这个目录提供空管问答、同快照原文回查、一次定向补查和证据图谱。Windows 集成分支是 `role5/windows-integration-ready`，以 `61b99bd` 为基线，运行代码与已复测的 [`c7ef42d`](https://github.com/Guodenaite/atc-knowledge-workbench/commit/c7ef42d) 一致。

## 给 7 号集成

- 在 Windows 基线集成时，使用 `role5/windows-integration-ready` 的 Agent 交付提交。
- 已有桌面和模型集成分支时，先确认工作区干净，再从交付分支同步 Agent 目录。组内交接表只同步 5 号的交付行。

```powershell
git fetch origin
git restore --source origin/role5/windows-integration-ready --staged --worktree -- services/agent
```

- 桌面通过 `ATC_AGENT_URL` 访问 Agent，默认地址为 `http://127.0.0.1:8767`。静态预览使用[仓库会话契约样例](../../contracts/session.example.json)。从实际 v2 快照生成联调会话可运行下文的回放脚本。
- 如果最终演示包含联网补查，按[独立的联网功能提交](https://github.com/Guodenaite/atc-knowledge-workbench/commit/b29b4bd)集成 `POST /v1/agent/public-search`，并单独验证官方规章入口。库内查证只需下面的三个服务。

## 本机启动

依照[知识库](../../database/README.md)和[模型网关](../models/README.md)说明安装依赖。在三个 PowerShell 窗口从仓库根目录分别启动服务。知识库默认地址为 `http://127.0.0.1:8765`，网关默认地址为 `http://127.0.0.1:8766`，可在 Agent 启动前通过 `ATC_KB_URL` 和 `ATC_MODELS_URL` 覆盖。

```powershell
# 知识库
Set-Location database
python -B -m atc_kb serve --db snapshots/atc-role1-full-20261208-v2/catalog.sqlite3

# 模型网关
Set-Location services/models
python -B -m atc_models serve

# Agent
Set-Location services/agent
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8767
```

在 Agent 目录发送[示例请求](examples/chat.request.json)。

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8767/v1/agent/chat -Method Post -ContentType 'application/json; charset=utf-8' -InFile .\examples\chat.request.json
```

## 会话和续查接口

| 接口或字段 | 调用约定 |
|---|---|
| `POST /v1/agent/chat` | 传 `question`、`selected_model` 和 `snapshot_id`。`enable_followup` 默认关闭。打开时可选一个有证据缺口的子问，沿条款关联、法规版本或改写关键词补查一次。 |
| `POST /v1/agent/clarify` | 条号有歧义时，从答案的 `clarification.choices` 选择法规及版本。提交原子问作为 `question`，并传 `selected_model`、`snapshot_id`、`content_sha256`、上一会话编号 `previous_run_id`、`subquestion_index` 和选定的 `document_id`、`version_id`。响应的 `resumed_from` 用于更新原会话里的对应子问。 |
| 子问和证据 | `answers` 逐项返回结论、`status` 和 `evidence_ids`。回答、查证事件和图谱关系的证据编号均指向同次会话的 `evidence`。用 `run_id` 定位会话，以 `snapshot_id` 和 `content_sha256` 固定资料。 |
| 查证过程与模型 | `search` 记录原子问、检索词和法规范围。`followup_decision` 记录每个子问的补查原因和决定，`follow_up` 记录实际动作。会话同时提供 `selected_model`、`actual_model` 和调用统计。网关菜单 `status == "available"` 映射为可选。 |
| 缺条件与异常 | 缺用户条件或法规选择时返回 `needs_input`，缺支持原文时返回 `insufficient`。无效选择返回 HTTP 422，快照摘要变化返回 409。错误响应含 `error.code` 和 `error.message`。 |

## 复测

下列命令在 `services/agent` 执行。单元测试覆盖弱匹配、版本和补查。回放脚本通过 mock 网关检查首查、补查、重号续查、版本锁定及图谱回指，生成可给桌面端查看的 v2 会话。对照脚本固定快照和模型，只切换补查开关，输出耗时、检索次数、引用和原始会话。

```powershell
python -X utf8 -B -m unittest discover -s tests -v
python -X utf8 -B examples/replay_followup.py --output-dir .\demo-sessions
python -X utf8 -B examples/compare_followup.py --model mock --output-dir .\demo-comparison
```

在已配置真实网关时，把对照脚本的 `--model` 换成验收用模型 ID。7 号用独立题库时记录提交、快照摘要、实际模型和调用编号，分别核对证据召回、引用支持和整题通过率。
