# -*- coding: utf-8 -*-
"""3 号数据集质检。

用法（在 data/samples/ 目录）：
    python -X utf8 -B tools/validate_samples.py
    python -X utf8 -B tools/validate_samples.py data/atc-sft-v1.0.jsonl

检查：字段、编号唯一、证据存在、状态与证据一致、配对完整、分组划分、
重复题、题型覆盖、证据覆盖。有错误时退出码为 1，并写出 reports/qc-report.md。
"""

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = ROOT.parent.parent
BUNDLE = REPO / "database" / "snapshots" / "atc-role1-full-20261208-v2" / "source-bundle.json"
REPORT = ROOT / "reports" / "qc-report.md"

REQUIRED = ["dataset_version", "sample_id", "group_id", "pair_id", "variant", "split",
            "type", "answer_basis", "question", "provided_evidence_ids", "sub_questions",
            "expected_action", "expected_followup", "rubric", "notes"]
TYPES = {"single", "cross_clause", "condition_exception", "version",
         "missing_condition", "out_of_scope"}
STATUS = {"supported", "needs_input", "insufficient"}
SPLITS = {"train", "dev"}
ACTIONS = {"answer", "ask_user", "state_insufficient", "answer_with_gap"}
BASIS = {"evidence", "version_metadata"}


def norm(text):
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[\s，。、；：？！“”‘’（）()《》·,.;:?!\-]+", "", text)


def default_dataset():
    manifest = ROOT / "data" / "manifest.json"
    if manifest.exists():
        version = json.loads(manifest.read_text(encoding="utf-8")).get("dataset_version")
        candidate = ROOT / "data" / f"{version}.jsonl"
        if version and candidate.exists():
            return candidate
    return sorted((ROOT / "data").glob("atc-sft-v*.jsonl"))[-1]


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else default_dataset()
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    evidence = {e["evidence_id"] for e in bundle["evidence"]}
    clauses = {c["clause_id"]: c for c in bundle["clauses"]}

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    errors, warnings = [], []

    ids = set()
    groups = defaultdict(set)
    pairs = defaultdict(list)
    qmap = defaultdict(list)

    for r in rows:
        sid = r.get("sample_id", "<无编号>")
        for field in REQUIRED:
            if field not in r:
                errors.append(f"{sid}: 缺字段 {field}")
        if set(r) - set(REQUIRED):
            warnings.append(f"{sid}: 多余字段 {sorted(set(r) - set(REQUIRED))}")
        if sid in ids:
            errors.append(f"{sid}: sample_id 重复")
        ids.add(sid)

        if r.get("split") not in SPLITS:
            errors.append(f"{sid}: split 非法 {r.get('split')}")
        if r.get("split") == "test":
            errors.append(f"{sid}: 终测集不得由 3 号交付")
        if r.get("type") not in TYPES:
            errors.append(f"{sid}: type 非法 {r.get('type')}")
        if r.get("expected_action") not in ACTIONS:
            errors.append(f"{sid}: expected_action 非法 {r.get('expected_action')}")
        if r.get("answer_basis") not in BASIS:
            errors.append(f"{sid}: answer_basis 非法 {r.get('answer_basis')}")

        groups[r["group_id"]].add(r["split"])
        if r.get("pair_id"):
            pairs[r["pair_id"]].append(r)
        qmap[norm(r["question"])].append(sid)

        provided = set(r["provided_evidence_ids"])
        for ev in provided:
            if ev not in evidence:
                errors.append(f"{sid}: provided 证据不存在 {ev}")

        subs = r["sub_questions"]
        if not subs:
            errors.append(f"{sid}: 没有子问")
        statuses = Counter(s["status"] for s in subs)
        for i, s in enumerate(subs):
            if s.get("sub_id") != f"q{i + 1}":
                errors.append(f"{sid}: sub_id 应为 q{i + 1}，实为 {s.get('sub_id')}")
            if s.get("status") not in STATUS:
                errors.append(f"{sid}/{s.get('sub_id')}: status 非法")
            gold = set(s.get("gold_evidence_ids", []))
            for ev in gold:
                if ev not in evidence:
                    errors.append(f"{sid}/{s.get('sub_id')}: gold 证据不存在 {ev}")
            if s["status"] == "supported":
                if not gold and r["answer_basis"] != "version_metadata":
                    errors.append(f"{sid}/{s.get('sub_id')}: supported 但无证据")
                if not gold <= provided:
                    errors.append(f"{sid}/{s.get('sub_id')}: gold 不在 provided 中")
                if not s.get("reference_conclusion"):
                    errors.append(f"{sid}/{s.get('sub_id')}: supported 但无参考结论")
            elif gold:
                errors.append(f"{sid}/{s.get('sub_id')}: {s['status']} 不应有 gold 证据")

        action = r["expected_action"]
        if action == "answer" and statuses.get("supported", 0) != len(subs):
            errors.append(f"{sid}: answer 但存在非 supported 子问")
        if action == "state_insufficient" and statuses.get("insufficient", 0) != len(subs):
            errors.append(f"{sid}: state_insufficient 但并非所有子问 insufficient")
        if action == "ask_user":
            if statuses.get("needs_input", 0) == 0:
                errors.append(f"{sid}: ask_user 但没有 needs_input 子问")
            if not r.get("expected_followup"):
                errors.append(f"{sid}: ask_user 但缺 expected_followup")
        if action == "answer_with_gap":
            if not (statuses.get("supported", 0) and
                    (statuses.get("insufficient", 0) or statuses.get("needs_input", 0))):
                errors.append(f"{sid}: answer_with_gap 但缺少“有答有缺”的组合")

        rubric = r.get("rubric", {})
        for ev in rubric.get("must_cite", []):
            if ev not in evidence:
                errors.append(f"{sid}: must_cite 证据不存在 {ev}")
        if r["variant"] == "missing_evidence" and not rubric.get("must_not"):
            warnings.append(f"{sid}: 缺证据版建议写 must_not")

    # 分组划分一致
    for g, splits in groups.items():
        if len(splits) > 1:
            errors.append(f"分组 {g} 同时出现在 {sorted(splits)}，会泄漏")

    # 配对完整
    pair_ids = set(pairs)
    for pid, items in pairs.items():
        variants = Counter(i["variant"] for i in items)
        if variants.get("complete") != 1 or variants.get("missing_evidence") != 1:
            errors.append(f"配对 {pid} 不是一齐全一缺证据：{dict(variants)}")
        if len({i["group_id"] for i in items}) != 1:
            errors.append(f"配对 {pid} 分组不一致")
        if len({i["split"] for i in items}) != 1:
            errors.append(f"配对 {pid} 划分不一致")
        if len({norm(i["question"]) for i in items}) != 1:
            errors.append(f"配对 {pid} 问题文本不一致")

    # 重复题
    for q, sids in qmap.items():
        if len(sids) > 2:
            warnings.append(f"问题重复 {len(sids)} 次：{sids}")

    # 覆盖
    used = Counter(ev for r in rows for ev in r["provided_evidence_ids"])
    gold_used = Counter(ev for r in rows for s in r["sub_questions"]
                        for ev in s["gold_evidence_ids"])
    uncovered = sorted(evidence - set(gold_used))
    by_type = Counter(r["type"] for r in rows)
    by_split = Counter(r["split"] for r in rows)

    lines = ["# 3 号数据集质检报告", "",
             f"- 文件：`{path.name}`",
             f"- 条数：{len(rows)}（train {by_split.get('train', 0)} / dev {by_split.get('dev', 0)}）",
             f"- 配对：{len(pair_ids)} 组",
             f"- 结果：{'通过，0 错误' if not errors else f'{len(errors)} 个错误'}，{len(warnings)} 条提示", "",
             "## 题型分布", "", "| 题型 | 条数 |", "|---|---|"]
    lines += [f"| {t} | {by_type[t]} |" for t in sorted(by_type)]
    lines += ["", "## 证据覆盖", "",
              f"- 输入证据覆盖（provided_evidence_ids 去重）：{len(used)} / {len(evidence)}。",
              f"- 参考答案引用覆盖（gold_evidence_ids 去重）：{len(gold_used)} / {len(evidence)}。", ""]
    if uncovered:
        lines += ["| 未被参考答案引用的证据 | 条款 |", "|---|---|"]
        for ev in uncovered:
            cid = ev.rsplit("-", 1)[0]
            c = clauses.get(cid, {})
            lines.append(f"| {ev} | {c.get('article_no', '?')} |")
        lines.append("")
    if errors:
        lines += ["## 错误", ""] + [f"- {e}" for e in errors] + [""]
    if warnings:
        lines += ["## 提示", ""] + [f"- {w}" for w in warnings] + [""]
    lines += ["## 复跑", "", "```powershell", "python -X utf8 -B tools/validate_samples.py", "```", ""]

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines), encoding="utf-8")

    print(f"条数 {len(rows)}，错误 {len(errors)}，提示 {len(warnings)}")
    for e in errors:
        print("ERROR:", e)
    print("报告：", REPORT)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
