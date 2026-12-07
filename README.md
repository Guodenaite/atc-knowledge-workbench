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

## 运行三栏桌面 demo

在本分支的仓库根目录运行以下命令（Node.js 22 或更新版本）。

```powershell
node apps/desktop/preview.mjs
```

打开终端显示的本机地址，点击“运行示例”。左栏记录本次会话，中栏展示两个子问及证据状态，右栏展示查证事件。点击第一项的“查看依据”可读取原文及定位，第二项展示缺少资料时的回答。重复运行会刷新当前示例。结束预览按 Ctrl+C。

此浏览器 demo 使用[模拟会话](contracts/session.example.json)，可离线运行。真实模型、知识库服务和 Windows 安装包留待后续联调。
