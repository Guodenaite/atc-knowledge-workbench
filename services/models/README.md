# 统一模型网关（4 号）

桌面菜单（6 号）和 Agent（5 号）只对接这一个入口。不论背后是千问、DeepSeek、实验室服务器上的 Qwen3-14B，还是模拟模型，模型列表、调用方式和错误格式都相同。密钥只留在运行网关的电脑上。

[接口样例](../../contracts/models.example.json) · [模型配置](models.toml)

## 启动

需要 Python 3.11 或更新版本。在本目录运行：

```powershell
python -m pip install .
python -B -m atc_models serve
```

网关在 `http://127.0.0.1:8766` 监听（2 号知识库占用 8765）。保留该窗口，在另一个窗口调用。不配任何密钥也能启动，此时只有模拟模型 `mock` 可用。

终端里直接看菜单或提问：

```powershell
python -B -m atc_models models
python -B -m atc_models chat --model mock "空中交通服务分哪几类？"
```

## 配置密钥

密钥放在本机环境变量，不写进仓库。PowerShell 中当前窗口生效：

```powershell
$env:DASHSCOPE_API_KEY = "sk-..."   # 通义千问（阿里云百炼）
$env:DEEPSEEK_API_KEY  = "sk-..."   # DeepSeek
$env:ATC_VLLM_API_KEY  = "..."      # 实验室服务器 vLLM 启动时设置的 --api-key
```

需要长期保存时用 `setx 变量名 "值"`，重新打开窗口后生效。

服务器上的两个 14B 选项还需要先打通 SSH 隧道，见下一节。

## 连接实验室模型

`qwen3-14b`（原版）与 `qwen3-14b-atc-sft`（空管微调版）由 4 号在实验室服务器上用同一个 vLLM 服务提供，只监听服务器本机 `127.0.0.1:8000`。组员经 SSH 隧道把它映射到自己电脑的 8000 端口，网关照常访问 `127.0.0.1:8000`。日常联调用 `mock` 即可，需要真实模型时再按下面申请。

服务器地址、端口和 vLLM 密钥由 4 号私下发送，不写进仓库，也不发群。组员使用专用账号 `atcguest`。该账号只能转发服务器的 8000 端口，不能登录或执行命令。

**第一次使用（每人一次）**

1. 生成自己的钥匙，把公钥发给 4 号：

   ```powershell
   ssh-keygen -t ed25519 -f $HOME\.ssh\atc_lab -C "你的编号"
   type $HOME\.ssh\atc_lab.pub
   ```

   发送的是 `type` 打印的那一行，以 `ssh-ed25519` 开头。同目录下不带 `.pub` 的 `atc_lab` 是私钥，不发给任何人。

2. 收到 4 号私发的 vLLM 密钥后，存入本机环境变量，然后重开 PowerShell：

   ```powershell
   setx ATC_VLLM_API_KEY "4 号私发的密钥"
   ```

**每次使用**

先开隧道。该窗口执行后没有任何输出，保持打开：

```powershell
ssh -N -L 8000:127.0.0.1:8000 -i $HOME\.ssh\atc_lab atcguest@<SSH 地址> -p <SSH 端口>
```

在另一个窗口确认，并分别调用两个模型：

```powershell
python -B -m atc_models models
python -B -m atc_models chat --model qwen3-14b "空中交通服务分哪几类？"
python -B -m atc_models chat --model qwen3-14b-atc-sft "空中交通服务分哪几类？"
```

预期两个 14B 选项为 `available`，两条调用都返回回答。

**排查**

| 现象 | 原因与处理 |
|---|---|
| 两个 14B 均为 `unreachable`，或调用返回 `unavailable` | 隧道没开或已断开（窗口关闭、电脑休眠），重新执行隧道命令；隧道正常时，向 4 号确认服务是否在线 |
| 两个 14B 均为 `missing_key` | 本机没有 `ATC_VLLM_API_KEY`，或设置后没有重开 PowerShell |
| 隧道报 `Address already in use` | 本机 8000 端口被占用，用 `netstat -ano \| findstr :8000` 找到并关闭占用程序 |
| 隧道报 `Permission denied (publickey)` | 4 号尚未加入你的公钥，或 `-i` 指向的不是 `atc_lab` 私钥 |
| 调用返回 `upstream_error` | 服务器上的 vLLM 出错，把调用编号和时间发给 4 号 |

实验室服务器不保证随时在线：4 号训练时推理服务会停止，容器重启后 SSH 端口可能变化。模型在线时段在群里约定。

服务器的启动与维护方法见[训练说明](training/README.md#启动推理服务)。

## 接口

### `GET /v1/models`：菜单列表

返回配置文件中的全部模型，顺序即菜单顺序。`status` 在请求时实时检测，结果缓存 5 秒。

| 字段 | 含义 |
|---|---|
| `id` | 程序使用的编号，调用和会话记录都用它 |
| `label` | 菜单显示名 |
| `kind` | `cloud` 云端 / `local` 自部署原版 / `sft` 自训 / `mock` 模拟 |
| `status` | `available` 可用 / `missing_key` 未配置密钥 / `unreachable` 服务未连接 |

检测规则：云端模型只检查本机是否配置了密钥，不为刷新菜单消耗调用；服务器上的模型询问 vLLM 当前是否加载了该模型，隧道未开、服务未启动或微调版尚未挂载时为 `unreachable`。

### `POST /v1/chat`：调用一个模型

请求体：

| 字段 | 必填 | 含义 |
|---|---|---|
| `model` | 是 | 模型 `id` |
| `messages` | 是 | 对话消息，`role` 为 `system`、`user` 或 `assistant` |
| `temperature` | 否 | 0–2 |
| `max_tokens` | 否 | 1–8192 |

返回 `call_id`、`actual_model`（实际调用的模型 `id`）、`content`、`latency_ms` 和可选的 `usage`。会话记录中的 `selected_model` 与 `actual_model` 都只写模型 `id`。

```powershell
$body = @{ model = "mock"; messages = @(@{ role = "user"; content = "空中交通服务分哪几类？" }) } | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:8766/v1/chat -Method Post -ContentType "application/json; charset=utf-8" -Body $body
```

网关只转发消息并取回回答，不检索知识库。检索、拼接原文和引用核对由 5 号的 Agent 完成。

### `GET /health`

返回 `{"status":"ok"}`，供桌面应用判断网关是否已启动。

## 错误

错误格式与 2 号知识库一致：`{"error":{"code":"...","message":"...","issues":[]}}`。`code` 供程序判断，`message` 给人看。

| HTTP | `code` | 含义 |
|---|---|---|
| 400 | `invalid_request` | 请求字段不合规，`issues` 给出字段路径 |
| 403 | `origin_not_allowed` | 来自非本机网页的请求 |
| 404 | `model_not_found` / `route_not_found` | 模型 `id` 或接口路径不存在 |
| 405 | `method_not_allowed` | 请求方法不对 |
| 413 / 415 | `request_too_large` / `unsupported_media_type` | 请求体过大或不是 JSON |
| 429 | `rate_limited` | 调用过于频繁或额度不足 |
| 502 | `auth_failed` | 服务方拒绝密钥 |
| 502 | `upstream_error` / `bad_response` | 服务方报错，或返回内容无法解析 |
| 503 | `missing_key` | 本机未配置该模型的密钥 |
| 503 | `unavailable` | 连不上服务（隧道未开、服务未启动） |
| 504 | `upstream_timeout` | 超过配置的超时时间仍未响应 |

## 调用日志

每次调用在 `~/.atc-workbench/logs/model-calls.jsonl` 追加一行（可用 `--log` 改路径），记录 `call_id`、所选模型 `id`、服务地址、请求的模型名、服务方实际返回的模型版本、耗时、成败和错误码。日志不记录密钥和对话内容。验收“切换菜单后请求确实发给了所选模型”和 7 号记录模型版本都以此为准。

## 增加或更换模型

只改 [`models.toml`](models.toml)，5、6 号无需改代码。凡是提供 OpenAI 兼容接口的服务（vLLM、Ollama、各家云端）都用 `provider = "openai_compatible"`。
