# 7 号第二轮独立验收 · Agent 接口

验收对象为 `role5/agent-hardening` 的 `41e0bd0`，知识库快照为 `atc-role1-full-20261208-v2`。在 Windows 上通过 Agent 会话接口串行提交 53 题，使用 `qwen-plus`、温度 0、每次检索最多 3 条候选，并开启定向补查。53 次会话均返回 HTTP 200，共 53 次模型调用、0 次重试，会话中实际发生 0 次定向补查。

| 项目 | 结果 |
|---|---|
| 双子问题的子问检索命中 | 1/50（2%），第一轮 `6fc6a4f` 的文本和结构化检索均为 0/50。此轮 50 个子问中有 48 个未返回候选。 |
| 全量题通过 | 0/53。完整双子问题 0/25，限证据题 0/25，条号歧义题 0/3。 |
| 基线通过而本轮失败 | 无法判定。基线 `6fc6a4f` 缺少 Agent 会话接口和逐题作答结果。 |

整题通过要求每个子问达到预期状态，且能作答的子问引用指定依据。此轮唯一命中的子问返回了正确的依据编号，同一题的另一子问未获得支持。

## 缺官方原文的专项回归

限证据题使用 25 个独立的受限知识库快照，每题只装入该题允许使用的原文。被移除原文的子问 **25/25 返回 `insufficient`**，没有误判为 `needs_input`。有原文的另一子问均未产生带正确引用的回答，所以限证据题整题通过数仍为 0。另有 3 道实际需要用户明确法规的题均返回 `insufficient`。

## 公开复跑

在被测提交的 `services/agent` 目录安装该分支声明的依赖，执行 `python -X utf8 -B -m unittest discover -s tests -v`。本轮 7 项通过，其中 `test_model_asking_for_official_text_does_not_block_evidence_lookup` 覆盖模型错误追问官方原文的情形。

按被测分支 README 启动知识库、模型网关和 Agent 后，向 `POST /v1/agent/chat` 提交公开问题「请查阅空管规则，指出哪条正文提到区域管制服务？」。设置 `snapshot_id=atc-role1-full-20261208-v2`、`selected_model=mock`，即可在首查事件检查改写和命中。公开例的改写为「空管规则 区域管制服务」，使用知识库查询接口实测命中 `KGZ-2022-006-001`。

请 2、5 号复跑公开案例，记录首查词、命中证据和返回状态。再用分支 README 的条号歧义示例核对 `needs_input`，并检查实际问句携带上下文时能否识别需要澄清的条号。封存题的全量复测由 7 号执行。

[第一轮公开复现](https://github.com/Guodenaite/atc-knowledge-workbench/pull/8) · [本轮汇总数据](agent-hardening-41e0bd0-summary.json)
