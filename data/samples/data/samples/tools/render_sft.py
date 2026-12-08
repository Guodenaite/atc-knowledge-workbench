# -*- coding: utf-8 -*-
"""把冻结样本渲染成 4 号可直接训练的 messages JSONL。

用法（在 data/samples/ 目录）：
    python -X utf8 -B tools/render_sft.py
    python -X utf8 -B tools/render_sft.py --input data/train.jsonl --output data/train.messages.jsonl

每条输出 {"messages":[{"role":"system"...},{"role":"user"...},{"role":"assistant"...}],
         "sample_id":..., "split":...}
证据原文来自 v2 快照；提示词只放“本次可用证据”，缺证据版因此能训练“说明缺口”。
"""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = ROOT.parent.parent
BUNDLE = REPO / "database" / "snapshots" / "atc-role1-full-20261208-v2" / "source-bundle.json"

SYSTEM = (
    "你是“空管知识工作台”的问答助手。必须遵守：\n"
    "1. 只依据【可用证据】和【知识库版本】作答，不得使用证据之外的知识；\n"
    "2. 每个结论后用（依据：证据编号）标注，证据编号必须来自【可用证据】；\n"
    "3. 缺少判断所必需的用户条件时，先追问，不要替用户假设；\n"
    "4. 证据不足时说明缺什么，不要编造条款、条号或结论。"
)


def load_bundle():
    b = json.loads(BUNDLE.read_text(encoding="utf-8"))
    docs = {d["document_id"]: d for d in b["documents"]}
    versions = {v["version_id"]: v for v in b["versions"]}
    clauses = {c["clause_id"]: c for c in b["clauses"]}
    evidence = {e["evidence_id"]: e for e in b["evidence"]}
    return docs, versions, clauses, evidence


def version_block(versions):
    lines = ["【知识库版本】"]
    for v in versions.values():
        pub = v.get("published_on") or "未知"
        eff = v.get("effective_on") or "未知"
        lines.append(f'- {v["version_id"]}：{v["version_label"]}；公布 {pub}；生效 {eff}')
    return "\n".join(lines)


def evidence_block(ids, evidence, clauses, versions, docs):
    if not ids:
        return "【可用证据】\n（本次没有检索到可用证据）"
    lines = ["【可用证据】"]
    for ev in ids:
        e = evidence[ev]
        c = clauses[e["clause_id"]]
        v = versions[c["version_id"]]
        d = docs[v["document_id"]]
        loc = e.get("locator", {})
        where = loc.get("paragraph") or (f'第{loc["page"]}页' if loc.get("page") else "")
        lines.append(f'[{ev}] {d["title"]}（{v["version_id"]}）{c["article_no"]} {where}'.rstrip())
        lines.append(e["original_text"].strip())
        lines.append("")
    return "\n".join(lines).rstrip()


def render_answer(rec):
    parts = []
    for i, s in enumerate(rec["sub_questions"], start=1):
        status = s["status"]
        if status == "supported":
            cite = "、".join(s["gold_evidence_ids"]) if s["gold_evidence_ids"] else "知识库版本信息"
            parts.append(f'{i}. {s["text"]}\n{s["reference_conclusion"]}（依据：{cite}）')
        elif status == "needs_input":
            parts.append(f'{i}. {s["text"]}\n{s["reference_conclusion"]}')
        else:
            concl = s["reference_conclusion"]
            if not concl.startswith("现有证据不足"):
                concl = "现有证据不足。" + concl
            parts.append(f'{i}. {s["text"]}\n{concl}')
    text = "\n\n".join(parts)
    if rec["expected_action"] == "ask_user" and rec.get("expected_followup"):
        text += "\n\n" + rec["expected_followup"]
    if rec["expected_action"] == "state_insufficient":
        text += "\n\n建议补充可定位的官方原文后再查证。"
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=None, help="默认渲染 train 和 dev 两份")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()

    docs, versions, clauses, evidence = load_bundle()
    ver = version_block(versions)

    def convert(rec):
        user = (
            f'【问题】\n{rec["question"]}\n\n'
            f'{ver}\n\n'
            f'{evidence_block(rec["provided_evidence_ids"], evidence, clauses, versions, docs)}'
        )
        return {
            "sample_id": rec["sample_id"],
            "split": rec["split"],
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": user},
                {"role": "assistant", "content": render_answer(rec)},
            ],
        }

    if args.input:
        src = Path(args.input)
        dst = Path(args.output or src.with_suffix(".messages.jsonl"))
        rows = [json.loads(x) for x in src.read_text(encoding="utf-8").splitlines() if x.strip()]
        with dst.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(convert(r), ensure_ascii=False) + "\n")
        print(f"{dst.name}: {len(rows)} 条")
        return

    for name in ("train", "dev"):
        src = ROOT / "data" / f"{name}.jsonl"
        if not src.exists():
            continue
        rows = [json.loads(x) for x in src.read_text(encoding="utf-8").splitlines() if x.strip()]
        out = ROOT / "data" / f"{name}.messages.jsonl"
        with out.open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(convert(r), ensure_ascii=False) + "\n")
        print(f"{out.name}: {len(rows)} 条")


if __name__ == "__main__":
    main()
