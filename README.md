# atc-knowledge-workbench

## 知识库与证据接口

`database/` 提供 SQLite 快照导入、文本和结构化检索、法规版本查询、原文及关联条款回查。

- [安装、接口及调用示例](database/README.md)
- [1 号 A 阶段条款快照、证据编号表与复跑](database/examples/role1_a/README.md)

《空地一体新航行系统技术》七人课程项目。目标是在 Windows 上完成一次可追溯的空管问答，点开原文依据，把结论整理为图谱和学习提纲，并保存到本地。

## 从这里开始

组员先读 [AGENTS.md](AGENTS.md)，按编号找到自己的输入、交付对象和验收方式。[三天协作图](docs/workflow.html)按 A–F 展开全部七人的任务。[交接记录](docs/handoffs.md)区分样例、真实接入和已验收交付。

## 模块与交付

| 成员 | 模块目录（含规划） | 首次下游交付 |
|---|---|---|
| 1 资料审核 | `data/sources/` | 给 2、3、7 号少量已审核条款、版本及来源位置 |
| 2 知识库 | `database/` | 给 3、5、7 号稳定证据编号、检索及回查样例 |
| 3 样本质检 | `data/samples/` | 给 4 号 10 条试训样本，给 5 号开发用例 |
| 4 模型训练 | `services/models/` | 给 5、6 号模型 ID、状态、调用格式，再交真实入口 |
| 5 Agent 编排 | `services/agent/` | 给 6 号同一会话的结论、事件、证据和图谱草案 |
| 6 Windows 桌面 | `apps/desktop/` | 与 7 号试装桌面空壳，之后交候选安装包及导出样例 |
| 7 集成评测 | `evaluation/` | 确认交接、维护主分支、独立终测与发布 |

`contracts/` 保存跨模块接口和样例，`docs/` 保存协作图、状态与复跑步骤。终测问题及标签由 7 号独立保管，开发联调用公开开发样例。

## 技术路线与当前进度

6 号先开发三栏交互原型。正式桌面计划采用 TypeScript + Tauri 2，调用本机 Python/FastAPI 后端。2 号以 SQLite 管理审核资料，5 号用 LangGraph 编排查证，4 号提供统一云端／本地／自训推理入口。公共知识库与个人专题分别保存。Windows 打包需要 Rust MSVC、Microsoft C++ Build Tools 和 WebView2。后续将本机后端封装为桌面随附程序，交给 7 号在无开发工具的 Windows 上试装。[Tauri 环境要求](https://v2.tauri.app/start/prerequisites/) · [随附程序](https://v2.tauri.app/develop/sidecar/)

下一项桌面验收是“安装 → 启动本机后端 → 显示就绪状态”。浏览器原型、真实问答、安装包分别记录验收状态。

## 运行引文阅读台

在仓库根目录运行 `node apps/desktop/preview.mjs`，打开终端给出的地址。查法规按文件浏览 v2 快照的 49 条条款。要使用关键词和条号查询，在另一终端从仓库根目录运行：

```powershell
cd database
python -B -m atc_kb serve --db snapshots/atc-role1-full-20261208-v2/catalog.sqlite3
```

### 首轮查证问答

同时启动知识库（8765）和模型网关（8766，见下节），再从仓库根目录另开 PowerShell 启动 Agent：

```powershell
cd services/agent
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8767
```

进入「问问题」，输入自由问题或点选问例，均会调用 Agent。默认优先选择 mock，可在「模型设置」切换到网关显示可用的模型。勾选「证据不足时补查一次」会允许一次定向补查。回答区显示所选模型、实际模型和补查次数。展开「查证过程」可核对调用编号，展开「证据图谱」可点开连线的原文。mock 返回可核对的候选原文，结论待真实模型验证。

默认使用 v2 快照。预览服务器的 `ATC_KB_URL`、`ATC_MODELS_URL`、`ATC_AGENT_URL` 分别配置知识库、网关、Agent 的服务地址。切换快照时设置 `ATC_SNAPSHOT_ID`，并确保知识库服务和仓库中的 `database/snapshots/<快照 ID>/source-bundle.json` 均包含该快照。

### 联调 4 号模型网关

保留阅读台预览窗口，另开 PowerShell，在仓库根目录执行：

```powershell
cd services/models
python -m pip install .
python -B -m atc_models serve
```

点击页面右上角的模型设置图标。菜单从本机 `127.0.0.1:8766/v1/models` 读取，优先选中可用的 mock。点击“发送测试消息”会向 `POST /v1/chat` 提交本次所选模型和消息。展开“调用详情”可查看网关返回的实际模型、耗时与调用编号。凭编号可在 `~/.atc-workbench/logs/model-calls.jsonl` 对照调用。缺密钥或不可达的选项显示原因。网关启动或配置变更后点击“刷新”。

“查看演示会话”展示模拟证据和缺口处理，独立于网关响应。按 Esc 回到阅读页。
