# -*- coding: utf-8 -*-
"""由 3 号样本定义生成冻结数据集。

用法（在 data/samples/ 目录）：
    python -X utf8 -B tools/build_dataset.py

输出：
    data/atc-sft-v1.1.jsonl      全量冻结集（含 split 字段）
    data/train.jsonl             训练集
    data/dev.jsonl               开发集
    data/dev_cases_role5.jsonl   给 5 号的开发用例（追问/缺证据/部分回答）
    data/manifest.json           条数、分组、划分与摘要
"""

import hashlib
import json
import sys
from collections import Counter, OrderedDict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                      # data/samples
REPO = ROOT.parent.parent               # 仓库根目录
BUNDLE = REPO / "database" / "snapshots" / "atc-role1-full-20261208-v2" / "source-bundle.json"

sys.path.insert(0, str(HERE))
from sample_defs import SAMPLES  # noqa: E402

DATASET_VERSION = "atc-sft-v1.1"
SNAPSHOT_ID = "atc-role1-full-20261208-v2"
DEV_GROUPS = {"g-person", "g-separation", "g-emergency", "g-version-cross", "g-need-input"}

TYPE_ORDER = ["single", "cross_clause", "condition_exception", "version",
              "missing_condition", "out_of_scope"]


def load_bundle():
    bundle = json.loads(BUNDLE.read_text(encoding="utf-8"))
    evidence = {e["evidence_id"]: e for e in bundle["evidence"]}
    return bundle, evidence


def build():
    bundle, evidence = load_bundle()
    records = []

    for idx, s in enumerate(SAMPLES, start=1):
        sample_id = f"R3-{idx:04d}"
        group = s["group"]
        split = "dev" if group in DEV_GROUPS else "train"
        subs = []
        for j, sub in enumerate(s["subs"], start=1):
            subs.append({
                "sub_id": f"q{j}",
                "text": sub["text"],
                "reference_conclusion": sub["conclusion"],
                "gold_evidence_ids": sub["evidence"],
                "status": sub["status"],
            })

        gold_union = []
        for sub in subs:
            for ev in sub["gold_evidence_ids"]:
                if ev not in gold_union:
                    gold_union.append(ev)

        provided = s["provided"] if s["provided"] is not None else list(gold_union)
        must_cite = s["must_cite"]
        if must_cite is None:
            must_cite = list(gold_union)

        rec = OrderedDict([
            ("dataset_version", DATASET_VERSION),
            ("sample_id", sample_id),
            ("group_id", group),
            ("pair_id", s["pair"]),
            ("variant", s["variant"]),
            ("split", split),
            ("type", s["type"]),
            ("answer_basis", s["basis"]),
            ("question", s["question"]),
            ("provided_evidence_ids", provided),
            ("sub_questions", subs),
            ("expected_action", s["action"]),
            ("expected_followup", s["followup"]),
            ("rubric", {"must_cite": must_cite, "must_not": s["must_not"]}),
            ("notes", s["note"]),
        ])
        records.append(rec)

    # ---------- 结构自检 ----------
    errors = []
    for r in records:
        for ev in r["provided_evidence_ids"]:
            if ev not in evidence:
                errors.append(f'{r["sample_id"]}: provided 证据不存在 {ev}')
        for sub in r["sub_questions"]:
            for ev in sub["gold_evidence_ids"]:
                if ev not in evidence:
                    errors.append(f'{r["sample_id"]}/{sub["sub_id"]}: gold 证据不存在 {ev}')
            if sub["status"] == "supported" and not sub["gold_evidence_ids"] \
                    and r["answer_basis"] != "version_metadata":
                errors.append(f'{r["sample_id"]}/{sub["sub_id"]}: supported 但无证据')
            if sub["status"] != "supported" and sub["gold_evidence_ids"]:
                errors.append(f'{r["sample_id"]}/{sub["sub_id"]}: {sub["status"]} 却有 gold 证据')
            if sub["status"] == "supported" and not set(sub["gold_evidence_ids"]) <= set(r["provided_evidence_ids"]):
                errors.append(f'{r["sample_id"]}/{sub["sub_id"]}: gold 不在 provided 中')
    if errors:
        raise SystemExit("样本自检失败：\n" + "\n".join(errors))

    return records, bundle


def main():
    records, bundle = build()
    (ROOT / "data").mkdir(parents=True, exist_ok=True)

    def dump(path, rows):
        with path.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    dump(ROOT / "data" / f"{DATASET_VERSION}.jsonl", records)
    dump(ROOT / "data" / "train.jsonl", [r for r in records if r["split"] == "train"])
    dump(ROOT / "data" / "dev.jsonl", [r for r in records if r["split"] == "dev"])

    # 给 5 号的开发用例：dev 里的非 supported 题，再补 4 道 train 中的纯证据不足题，
    # 保证“追问 / 部分回答 / 说明缺口”三类动作都覆盖到。train 样本只作联调，不参与终测。
    role5 = [r for r in records if r["split"] == "dev" and
             (r["variant"] == "missing_evidence" or
              any(s["status"] != "supported" for s in r["sub_questions"]))]
    extra = [r for r in records if r["split"] == "train" and
             r["expected_action"] == "state_insufficient"][:4]
    dump(ROOT / "data" / "dev_cases_role5.jsonl", role5 + extra)

    blob = "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records)
    provided_used = {e for r in records for e in r["provided_evidence_ids"]}
    gold_used = {e for r in records for s in r["sub_questions"] for e in s["gold_evidence_ids"]}
    manifest = OrderedDict([
        ("dataset_version", DATASET_VERSION),
        ("snapshot_id", "atc-role1-full-20261208-v2"),
        ("snapshot_content_sha256", None),
        ("built_from", "tools/sample_defs.py"),
        ("total", len(records)),
        ("by_split", dict(Counter(r["split"] for r in records))),
        ("by_action", dict(Counter(r["expected_action"] for r in records))),
        ("by_type", dict(Counter(r["type"] for r in records))),
        ("by_group", dict(Counter(r["group_id"] for r in records))),
        ("pairs", len({r["pair_id"] for r in records if r["pair_id"]})),
        ("evidence_used", len(provided_used)),
        ("gold_evidence_used", len(gold_used)),
        ("evidence_total", len(bundle["evidence"])),
        ("content_sha256", hashlib.sha256(blob.encode("utf-8")).hexdigest()),
    ])
    bundle_sha = hashlib.sha256(
        json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    manifest["snapshot_content_sha256"] = bundle_sha
    (ROOT / "data" / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f'生成 {len(records)} 条：train={manifest["by_split"].get("train", 0)} '
          f'dev={manifest["by_split"].get("dev", 0)}')
    print("题型：", manifest["by_type"])
    print("输入证据覆盖：", manifest["evidence_used"], "/", manifest["evidence_total"])
    print("sha256:", manifest["content_sha256"])


if __name__ == "__main__":
    main()
