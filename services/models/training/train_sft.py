"""Qwen3 LoRA 监督微调。

试训（C 阶段，验证读取、训练、保存）：
    python train_sft.py --base-model /private/atc_kb/models/Qwen3-14B --limit 10 --eval-limit 3 --epochs 1 --output /private/atc_kb/outputs/smoke

正式训练（D 阶段）：
    python train_sft.py --base-model /private/atc_kb/models/Qwen3-14B --output /private/atc_kb/outputs/atc-sft-v1.0-r16

输出目录：
    adapter/          验证集损失最低那一轮的 LoRA 适配器，vLLM 直接挂载
    checkpoint-*/     每轮的检查点
    run_info.json     基座、数据版本与摘要、训练参数、逐步损失、环境与提交号
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from datetime import datetime, timezone
from pathlib import Path

from common import DEFAULT_DEV, DEFAULT_TRAIN, dataset_info, encode_example, environment_info, git_commit, read_jsonl  # 先于 transformers 导入

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, Trainer, TrainingArguments

WARMUP_RATIO = 0.1
LORA_TARGETS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-model", required=True, help="基座模型目录，如 /private/atc_kb/models/Qwen3-14B")
    p.add_argument("--output", required=True, help="输出目录")
    p.add_argument("--train", type=Path, default=DEFAULT_TRAIN)
    p.add_argument("--dev", type=Path, default=DEFAULT_DEV)
    p.add_argument("--limit", type=int, default=None, help="只取前 N 条训练样本（试训用）")
    p.add_argument("--eval-limit", type=int, default=None, help="只取前 N 条开发样本算损失")
    p.add_argument("--epochs", type=float, default=3)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--batch-size", type=int, default=1)
    p.add_argument("--grad-accum", type=int, default=4)
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--lora-alpha", type=int, default=32)
    p.add_argument("--lora-dropout", type=float, default=0.05)
    p.add_argument("--max-length", type=int, default=4096)
    p.add_argument("--seed", type=int, default=42)
    return p.parse_args()


class ListDataset(torch.utils.data.Dataset):
    def __init__(self, items):
        self.items = items

    def __len__(self):
        return len(self.items)

    def __getitem__(self, index):
        return self.items[index]


def make_collator(pad_id: int):
    def collate(batch):
        width = max(len(item["input_ids"]) for item in batch)
        input_ids, labels, mask = [], [], []
        for item in batch:
            gap = width - len(item["input_ids"])
            input_ids.append(item["input_ids"] + [pad_id] * gap)
            labels.append(item["labels"] + [-100] * gap)
            mask.append([1] * len(item["input_ids"]) + [0] * gap)
        return {
            "input_ids": torch.tensor(input_ids),
            "labels": torch.tensor(labels),
            "attention_mask": torch.tensor(mask),
        }

    return collate


def encode_file(tokenizer, path: Path, limit: int | None, max_length: int):
    rows = read_jsonl(path)[:limit] if limit else read_jsonl(path)
    items = [encode_example(tokenizer, row["messages"], max_length) for row in rows]
    lengths = [len(item["input_ids"]) for item in items]
    print(f"{path.name}: {len(items)} 条，token 长度 最短 {min(lengths)} / 平均 {sum(lengths) // len(lengths)} / 最长 {max(lengths)}")
    return [row["sample_id"] for row in rows], items


def main() -> None:
    args = parse_args()
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    started = time.time()

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    train_ids, train_items = encode_file(tokenizer, args.train, args.limit, args.max_length)
    dev_ids, dev_items = encode_file(tokenizer, args.dev, args.eval_limit, args.max_length)

    use_cuda = torch.cuda.is_available()
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        dtype=torch.bfloat16 if use_cuda else torch.float32,
        attn_implementation="sdpa",
        device_map={"": 0} if use_cuda else None,
    )
    model.config.use_cache = False
    model.enable_input_require_grads()
    lora = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        target_modules=LORA_TARGETS,
        bias="none",
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    steps_per_epoch = math.ceil(len(train_items) / (args.batch_size * args.grad_accum))
    total_steps = math.ceil(steps_per_epoch * args.epochs)
    warmup_steps = max(1, round(WARMUP_RATIO * total_steps))  # 直接给步数：transformers 5.x 已移除 warmup_ratio
    print(f"每轮 {steps_per_epoch} 步，共 {total_steps} 步，预热 {warmup_steps} 步")

    training_args = TrainingArguments(
        output_dir=str(output),
        num_train_epochs=args.epochs,
        learning_rate=args.lr,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        lr_scheduler_type="cosine",
        warmup_steps=warmup_steps,
        weight_decay=0.0,
        bf16=use_cuda,
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        logging_steps=1,
        eval_strategy="epoch",
        save_strategy="epoch",
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        save_only_model=True,
        report_to="none",
        remove_unused_columns=False,
        dataloader_num_workers=0,
        seed=args.seed,
    )
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=ListDataset(train_items),
        eval_dataset=ListDataset(dev_items),
        data_collator=make_collator(tokenizer.pad_token_id),
    )
    trainer.train()

    adapter_dir = output / "adapter"
    trainer.model.save_pretrained(adapter_dir)
    tokenizer.save_pretrained(adapter_dir)

    history = trainer.state.log_history
    evals = [{"epoch": h["epoch"], "eval_loss": h["eval_loss"]} for h in history if "eval_loss" in h]
    run_info = {
        "run_name": output.name,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duration_seconds": round(time.time() - started),
        "base_model": str(Path(args.base_model).resolve()),
        "adapter": str(adapter_dir.resolve()),
        "best_checkpoint": trainer.state.best_model_checkpoint,
        "best_eval_loss": trainer.state.best_metric,
        "eval_by_epoch": evals,
        "data": {
            **dataset_info(args.train, args.dev),
            "train_count": len(train_items),
            "dev_count": len(dev_items),
            "train_sample_ids": train_ids,
            "dev_sample_ids": dev_ids,
        },
        "params": {
            k: v if not isinstance(v, Path) else str(v)
            for k, v in vars(args).items()
            if k not in ("base_model", "output")
        }
        | {"lora_targets": LORA_TARGETS, "loss_on": "assistant only", "enable_thinking": False, "scheduler": "cosine", "warmup_steps": warmup_steps, "total_steps": total_steps},
        "git_commit": git_commit(),
        "environment": environment_info(),
        "log_history": history,
    }
    (output / "run_info.json").write_text(json.dumps(run_info, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n各轮开发集损失：", ", ".join(f"第{e['epoch']:g}轮 {e['eval_loss']:.4f}" for e in evals))
    print(f"选用：{trainer.state.best_model_checkpoint}（eval_loss={trainer.state.best_metric:.4f}）")
    print(f"适配器：{adapter_dir}")
    print(f"记录：{output / 'run_info.json'}")


if __name__ == "__main__":
    main()
