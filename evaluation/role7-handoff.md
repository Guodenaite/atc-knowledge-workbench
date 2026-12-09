# 7 号阶段验收 · 2026-12-09

本地复验基线为 6fc6a4f9c7389b47d79095ec636531b5551488b3。环境为 Windows、Python 3.12.16、Pydantic 2.14.3。数据库快照 atc-role1-full-20261208-v2 内容指纹 df61668446d783f29ab6764ef5ad27e14919d874c62879d2659023b2ab70a95a。该快照在资料包中标作 sample。

| 检查 | 接收方实测 | 复跑条件 |
|---|---|---|
| 数据库接口 | 14/14 通过 | 在 database 运行 python -X utf8 -B -m unittest discover -s tests -q，需可写临时目录 |
| 公开回放 | 10/10 通过，原文与批量回查断言通过 | 同目录运行 python -X utf8 -B -m examples.role1_v2.replay，输出见 database-replay.json |
| 公开样本 | 重建 86 条，训练 61、开发 25，质检 0 错误、0 提示 | 在 data/samples 依次运行 tools/build_dataset.py、tools/validate_samples.py、tools/render_sft.py |
| 浏览器与模型网关 | Edge 打开联调会话，选择 mock，发送后页面显示与日志相同的调用编号 6228454670b9，实际模型 mock。缺密钥请求记录 missing_key | 按根 README 启动预览和模型网关。用新调用编号回查网关日志。故障复跑在测试进程中清空 DASHSCOPE_API_KEY |
| 全句自然语言检索 | 同一快照、每个子问原样查询、各取前 3 条。25 道双子问题，两种模式均为 0/50 子问命中指定证据、0/25 整题全覆盖 | 7 号持有逐题结果。两种模式各 50 次调用累计约 180、186 毫秒，含本机波动和重复子问。仅代表当前查询方式 |

## 发给 2、5 号的公开复现案例

在 database 目录进入 Python，使用以下代码。短查询回放已有单独记录。

```python
from pathlib import Path
from atc_kb import KnowledgeBase, SQLiteCatalog, SearchRequest
snapshot = "atc-role1-full-20261208-v2"
kb = KnowledgeBase(SQLiteCatalog(Path("snapshots", snapshot, "catalog.sqlite3").resolve()))
for mode in ("text", "structured"):
    for query in ("请查阅空管规则，指出哪条正文提到区域管制服务？", "区域管制服务"):
        result = kb.search(snapshot, SearchRequest(mode=mode, query=query, top_k=3))
        print(mode, query, [hit.evidence.evidence_id for hit in result.data.hits])
```

预期定位空管规则第六条。当前 query_terms 按空白切词，完整中文问句可能产生一个过长的检索词。请 2、5 号用公开案例复核，记录检索输入、候选 ID 和是否经过查询改写，然后交回修复版本。7 号在新提交上复测。

## 评分与发布交接

冻结候选题集 53 条，25 对齐证据与限证据题，加 3 道条号歧义题。封存文件与逐题日志位于仓库外。SHA-256 为 d2b9236821e59f6c68872d99d4e3a1a37fb47cd0872772bd77e9648554d51b73。公开样本覆盖全部证据，部分子问与公开主题相近。已检查完整题面及双证据组合，仍需组员核对情景近似和标签。重复子问按组统计。请一位未编答案的组员私下抽查分层样本，记录题号、异议及日期。

评分按子问记录结论正确、引用原文能否支持结论、遗漏条件、适当追问、证据不足、误答和误拒答。全覆盖要求所有可答子问均获支持。限证据题只允许使用附件。各实验固定题集、库、配置，保存实际模型版本、调用编号、耗时与调用次数。

| 待交接 | 提供方 | 验收动作 |
|---|---|---|
| 直接回答、补查后回答、仍缺证据三组真实会话及两种运行模式 | 5 号 | 固定模型，比较单次检索与限次补查，逐项回查引用 |
| 可调用的模型版本与重载的微调模型 | 4 号 | 同题同证据，核实日志中的真实模型；比较同一基座微调前后 |
| Windows 安装包、示例专题及三种导出 | 6 号 | 干净 Windows 安装，启动后端，检查缺密钥、超时、保存重启、离线 HTML 与 JSON 回导 |
| 干净测试机与独立演示人 | 7 号协调 | 记录 Windows 版本、安装包哈希和环境。请未参与后端开发的组员从安装开始，查证后点开图谱来源、保存、重开及导出，并回报通过项、失败步骤及日志 |

公开演示题沿用方案中的民航法施行日期与空管管制服务分类。演示人分别打开两项出处，换模型重跑，保存专题并离线打开图谱。最终发布待补实机验收与演示人反馈。
