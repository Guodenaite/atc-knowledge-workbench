# 3 号数据集质检报告

- 文件：`atc-sft-v1.1.jsonl`
- 条数：126（train 101 / dev 25）
- 配对：8 组
- 结果：通过，0 错误，0 条提示

## 题型分布

| 题型 | 条数 |
|---|---|
| condition_exception | 19 |
| cross_clause | 25 |
| missing_condition | 22 |
| out_of_scope | 14 |
| single | 28 |
| version | 18 |

## 证据覆盖

- 输入证据覆盖（provided_evidence_ids 去重）：49 / 49。
- 参考答案引用覆盖（gold_evidence_ids 去重）：48 / 49。

| 未被参考答案引用的证据 | 条款 |
|---|---|
| MHL-2025-202-001 | 第二百零二条 |

## 复跑

```powershell
python -X utf8 -B tools/validate_samples.py
```
