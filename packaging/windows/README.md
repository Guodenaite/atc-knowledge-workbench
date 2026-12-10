# Windows x64 验收包

此候选版采用每用户安装器、随包 Python/Node 运行时及 WinForms / WebView2 原生窗口。目标机需要 Windows x64、.NET Framework 4.6.2+ 和 Microsoft Edge WebView2 Runtime。首次装包与 mock 运行可离线完成。用户数据在 `%LOCALAPPDATA%\ATCWorkbench\user`，后续安装会更新开始菜单入口。

## 7 号验收

1. 在无 Python、Node 开发环境的 Windows 机器上核对交付的 SHA-256，运行 setup，打开开始菜单的「空管知识工作台」。
2. 在「回答方式」选择「仅查原文」，问“民航法第31条及其关联条款分别有什么规定？”，勾选补查。核对实际模型、补查次数和图谱连线，点开第三十四条原文，保存专题。关闭窗口后检查本包启动的服务进程退出，重新打开确认专题仍存在。
3. 断网重开阅读台并复验 mock；在同一用户会话再次启动，若本机 4196 已被占用应提示启动失败。安装器和构建机自检通过后，仍需在干净机完成这一轮独立验收。
4. 实验室模型验收前先按 [4 号接入说明](../../services/models/README.md) 确认隧道与凭据。网关读取启动时的 `ATC_VLLM_API_KEY`，本包默认访问本机转发端口 8000。使用当前 PowerShell 内设置的环境变量时，可在该窗口启动开始菜单快捷方式。不要将密码、公钥授权名单或服务器地址加入安装包。
5. 由 7 号在校内分别选「通用问答」（基座）和「空管专业问答」（v1.1），用同一快照和同一道题验证。建议先问“民航法第262条的施行日期是什么？”，再验收关联补查题。从用户可见的回答及引用记录支持状态和原文。按时间在安装版日志 `%LOCALAPPDATA%\ATCWorkbench\user\model-calls.jsonl` 核对 model_id、call_id、ok、returned_upstream_model。逐句核对结论是否受原文支持。HTTP 200 或菜单 available 单独不足以验收。记录失败及上游错误码。

## 构建

在仓库根目录使用干净的 Windows x64 CPython 3.12 虚拟环境，安装 `services/agent/requirements.txt`，并确保 Node.js 22+ 在 PATH。构建机用随 Windows 的 .NET Framework C# 编译器；构建阶段联网取当前 Node.js 版本的许可证及固定 SHA-256 的微软 WebView2 SDK。使用以下命令：

```powershell
python -X utf8 -B packaging/windows/build.py --output "$env:TEMP\atc-release"
Get-FileHash "$env:TEMP\atc-release\*.exe" -Algorithm SHA256
```

安装包只复制清单中指定的产品程序、v2 数据库、问例、运行依赖与许可证。安装后 `build.json` 可核对 Git 提交与运行时版本。用户数据、模型权重和日志由各自环境保留。本版为未签名课程验收包，桌面宿主使用 WinForms + WebView2。

## 自检与故障记录

安装后从开始菜单快捷方式的“起始位置”打开 PowerShell，执行 `.\runtime\python\python.exe -B .\launcher.py --verify`。自检从安装目录启动三项后端及 UI，通过 UI 的同源接口跑 mock 补查、回读证据，再释放子进程。先关掉正在运行的阅读台以释放固定 UI 端口。排障时查看 `%LOCALAPPDATA%\ATCWorkbench\user\startup.log` 与同目录的 `model-calls.jsonl`。提交给 7 号的验收记录应附安装包哈希、Windows/Edge 版本、模型、运行编号、失败案例。

离线构建可设置 ATC_WEBVIEW2_SDK 指向已下载的匹配 nupkg，设置 ATC_NODE_LICENSE 指向相同 Node 版本的官方 LICENSE。SDK 使用同一校验值验证。
