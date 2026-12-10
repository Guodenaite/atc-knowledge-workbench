"""训练与评测共用：读取 3 号的 messages 数据、按 Qwen3 模板拼接、记录数据版本。

Qwen3 默认开启思考模式。网关调用时传 enable_thinking=false，模板会在回答前放一个空的
<think></think>。训练时按同样的方式拼接，保证训练和推理看到的前缀一致。
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path
from typing import Any

# transformers 5.x 默认从 Hugging Face Hub 下载加速内核（需要 triton 和外网），这里关闭，
# 保证 Windows 可跑、服务器不依赖外网、每次运行用同一套算子。须在导入 transformers 之前设置。
os.environ.setdefault("USE_HUB_KERNELS", "NO")

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLES_DIR = REPO_ROOT / "data" / "samples" / "data"
DEFAULT_TRAIN = SAMPLES_DIR / "train.messages.jsonl"
DEFAULT_DEV = SAMPLES_DIR / "dev.messages.jsonl"
DEFAULT_DEV_LABELS = SAMPLES_DIR / "dev.jsonl"
MANIFEST = SAMPLES_DIR / "manifest.json"

END_OF_TURN = "<|im_end|>"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def file_sha256(path: Path) -> str:
    """按 LF 换行计算，Windows 检出的 CRLF 文件与服务器上的结果一致。"""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def dataset_info(*paths: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"files": {str(p.relative_to(REPO_ROOT)) if p.is_relative_to(REPO_ROOT) else str(p): file_sha256(p) for p in paths}}
    if MANIFEST.exists():
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for key in ("dataset_version", "snapshot_id", "content_sha256", "by_split"):
            info[key] = manifest.get(key)
    return info


def git_commit() -> str | None:
    """提交号；训练代码有未提交改动时加 -dirty，提示该次运行无法仅凭提交号复现。"""
    try:
        head = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        dirty = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "status", "--porcelain", "--", "services/models/training"],
            capture_output=True, text=True, timeout=10,
        )
        commit = head.stdout.strip()
        if not commit:
            return None
        return commit + ("-dirty" if dirty.stdout.strip() else "")
    except (OSError, subprocess.SubprocessError):
        return None


def environment_info() -> dict[str, Any]:
    import torch
    import transformers
    import peft

    info = {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "peft": peft.__version__,
        "cuda": torch.version.cuda,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }
    return info


def prompt_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    if messages[-1]["role"] != "assistant":
        raise ValueError("最后一条消息应为 assistant 参考回答")
    return messages[:-1]


def render_prompt(tokenizer, messages: list[dict[str, str]]) -> str:
    """system + user，结尾是 assistant 的开头（含空思考块），模型从这里开始生成。"""
    return tokenizer.apply_chat_template(
        prompt_messages(messages), tokenize=False, add_generation_prompt=True, enable_thinking=False
    )


def encode_example(tokenizer, messages: list[dict[str, str]], max_length: int) -> dict[str, list[int]]:
    """只对 assistant 回答（含结束符）计算损失，system 和 user 部分的标签为 -100。"""
    prompt_text = render_prompt(tokenizer, messages)
    answer_text = messages[-1]["content"] + END_OF_TURN + "\n"

    full_text = tokenizer.apply_chat_template(messages, tokenize=False, enable_thinking=False)
    if full_text != prompt_text + answer_text:
        raise ValueError(
            "聊天模板拼接结果与“提示 + 回答”不一致，训练格式会和推理时不同。\n"
            f"模板结果末尾：{full_text[-200:]!r}\n拼接结果末尾：{(prompt_text + answer_text)[-200:]!r}"
        )

    prompt_ids = tokenizer(prompt_text, add_special_tokens=False)["input_ids"]
    answer_ids = tokenizer(answer_text, add_special_tokens=False)["input_ids"]
    input_ids = prompt_ids + answer_ids
    if len(input_ids) > max_length:
        raise ValueError(f"样本长度 {len(input_ids)} 超过 --max-length {max_length}，请调大而不是截断")
    return {
        "input_ids": input_ids,
        "labels": [-100] * len(prompt_ids) + answer_ids,
    }
