"""在开发集上重载模型并推理，保存逐条输出，供微调前后对比。

微调前基线（原版基座）：
    python eval_dev.py --base-model /private/atc_kb/models/Qwen3-14B --output /private/atc_kb/outputs/eval/base

微调后（基座 + 适配器）：
    python eval_dev.py --base-model /private/atc_kb/models/Qwen3-14B --adapter /private/atc_kb/outputs/atc-sft-v1.0-r16/adapter --output /private/atc_kb/outputs/eval/sft-v1.0-r16

输出：
    outputs.jsonl  每条：题目编号、题型、预期动作、模型回答、参考回答、引用检查
    summary.json   汇总：引用了证据之外编号的条数、参考证据召回、按预期动作分组的统计

自动指标只检查格式与引用，回答内容是否正确仍需人工或 7 号按评分口径判断。
“疑似追问”按回答中是否有问号判断，仅供参考。
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import defaultdict
from pathlib import Path

from common import DEFAULT_DEV, DEFAULT_DEV_LABELS, dataset_info, environment_info, git_commit, read_jsonl, render_prompt  # 先于 transformers 导入

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

EVIDENCE_ID = re.compile(r"\b[A-Z]{2,5}-\d{4}-\d{3}-\d{3}\b")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-model", required=True)
    p.add_argument("--adapter", default=None, help="LoRA 适配器目录；不填则评测原版基座")
    p.add_argument("--output", required=True)
    p.add_argument("--dev", type=Path, default=DEFAULT_DEV)
    p.add_argument("--labels", type=Path, default=DEFAULT_DEV_LABELS)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--batch-size", type=int, default=4)
    p.add_argument("--max-new-tokens", type=int, default=1024)
    return p.parse_args()


def check(answer: str, label: dict) -> dict:
    cited = sorted(set(EVIDENCE_ID.findall(answer)))
    provided = set(label["provided_evidence_ids"])
    gold = {e for sq in label["sub_questions"] for e in sq.get("gold_evidence_ids", [])}
    return {
        "cited_ids": cited,
        "cited_outside_provided": sorted(set(cited) - provided),
        "gold_ids": sorted(gold),
        "gold_recall": round(len(gold & set(cited)) / len(gold), 3) if gold else None,
        "has_question_mark": ("？" in answer) or ("?" in answer),
        "think_leaked": "<think>" in answer,
    }


def summarize(rows: list[dict]) -> dict:
    by_action: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_action[row["expected_action"]].append(row)
    recalls = [r["check"]["gold_recall"] for r in rows if r["check"]["gold_recall"] is not None]
    return {
        "count": len(rows),
        "cited_outside_provided": sum(1 for r in rows if r["check"]["cited_outside_provided"]),
        "think_leaked": sum(1 for r in rows if r["check"]["think_leaked"]),
        "mean_gold_recall": round(sum(recalls) / len(recalls), 3) if recalls else None,
        "by_expected_action": {
            action: {
                "count": len(items),
                "with_question_mark": sum(1 for r in items if r["check"]["has_question_mark"]),
                "no_citation": sum(1 for r in items if not r["check"]["cited_ids"]),
            }
            for action, items in sorted(by_action.items())
        },
    }


def main() -> None:
    args = parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    started = time.time()

    samples = read_jsonl(args.dev)
    if args.limit:
        samples = samples[: args.limit]
    labels = {row["sample_id"]: row for row in read_jsonl(args.labels)}

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    tokenizer.padding_side = "left"
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    use_cuda = torch.cuda.is_available()
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        dtype=torch.bfloat16 if use_cuda else torch.float32,
        attn_implementation="sdpa",
        device_map={"": 0} if use_cuda else None,
    )
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
    model.eval()
    model_name = f"{Path(args.base_model).name}+{Path(args.adapter).parent.name}" if args.adapter else Path(args.base_model).name
    print(f"评测 {model_name}，共 {len(samples)} 条")

    rows = []
    for start in range(0, len(samples), args.batch_size):
        batch = samples[start : start + args.batch_size]
        prompts = [render_prompt(tokenizer, s["messages"]) for s in batch]
        enc = tokenizer(prompts, return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
        with torch.no_grad():
            out = model.generate(**enc, max_new_tokens=args.max_new_tokens, do_sample=False, temperature=None, top_p=None, top_k=None)
        for sample, ids in zip(batch, out[:, enc["input_ids"].shape[1] :]):
            answer = tokenizer.decode(ids, skip_special_tokens=True).strip()
            label = labels[sample["sample_id"]]
            rows.append({
                "sample_id": sample["sample_id"],
                "type": label["type"],
                "expected_action": label["expected_action"],
                "question": label["question"],
                "answer": answer,
                "reference": sample["messages"][-1]["content"],
                "check": check(answer, label),
            })
        print(f"  {min(start + args.batch_size, len(samples))}/{len(samples)}")

    with (output / "outputs.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {
        "model": model_name,
        "base_model": str(Path(args.base_model).resolve()),
        "adapter": str(Path(args.adapter).resolve()) if args.adapter else None,
        "decoding": {"do_sample": False, "max_new_tokens": args.max_new_tokens, "enable_thinking": False},
        "data": dataset_info(args.dev, args.labels),
        "git_commit": git_commit(),
        "environment": environment_info(),
        "duration_seconds": round(time.time() - started),
        **summarize(rows),
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("count", "cited_outside_provided", "think_leaked", "mean_gold_recall", "by_expected_action")}, ensure_ascii=False, indent=2))
    print(f"逐条输出：{output / 'outputs.jsonl'}")


if __name__ == "__main__":
    main()
