"""Replay the short-query comparison and follow a relation to its evidence."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

from atc_kb import EvidenceBatchRequest, KnowledgeBase, LookupRequest, SearchRequest, SQLiteCatalog


SNAPSHOT_ID = "atc-role1-full-20261208-v2"
SNAPSHOT_SHA256 = "df61668446d783f29ab6764ef5ad27e14919d874c62879d2659023b2ab70a95a"
TOP_K = 3


@dataclass(frozen=True)
class Case:
    query: str
    before: tuple[str, ...]
    status: str
    after: tuple[str, ...] = ()
    choices: tuple[tuple[str, str], ...] = ()


CASES = (
    Case("民航法第34条", (), "matched", ("MHL-2025-034-001",)),
    Case("民航法 第三十一条", ("MHL-2025-031-001", "KGZ-2022-031-001", "MHL-2025-011-001"),
         "matched", ("MHL-2025-031-001",)),
    Case("《中华人民共和国民用航空法》第８６条", (), "matched", ("MHL-2025-086-001",)),
    Case("空管规则第225条", (), "matched", ("KGZ-2022-225-001",)),
    Case("空管规则 第六条", ("KGZ-2022-006-001", "KGZ-2022-004-001", "KGZ-2022-005-001"),
         "matched", ("KGZ-2022-006-001",)),
    Case("第31条", (), "needs_input", choices=(("KGZ", "KGZ-2022"), ("MHL", "MHL-2025"))),
    Case("第七十九条", ("KGZ-2022-079-001", "MHL-2025-079-001"), "needs_input",
         choices=(("KGZ", "KGZ-2022"), ("MHL", "MHL-2025"))),
    Case("民航法第999条", (), "no_match"),
    Case("空管规则 区域管制服务", ("KGZ-2022-006-001", "KGZ-2022-004-001", "KGZ-2022-005-001"),
         "matched", ("KGZ-2022-006-001",)),
    Case("民航法 区域管制服务", ("KGZ-2022-006-001", "MHL-2025-011-001", "MHL-2025-031-001"), "no_match"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="复跑 1 号 v2 快照的短查询对照和关联回查")
    default_db = Path(__file__).resolve().parents[2] / "snapshots" / SNAPSHOT_ID / "catalog.sqlite3"
    parser.add_argument("--db", type=Path, default=default_db)
    kb = KnowledgeBase(SQLiteCatalog(parser.parse_args().db))
    pin = {"expected_sha256": SNAPSHOT_SHA256}
    snapshot = kb.snapshot(SNAPSHOT_ID, **pin)

    comparison = []
    for case in CASES:
        before = kb.search(SNAPSHOT_ID, SearchRequest(mode="structured", query=case.query, top_k=TOP_K), **pin).data
        after = kb.lookup(SNAPSHOT_ID, LookupRequest(query=case.query, top_k=TOP_K), **pin).data
        before_ids = tuple(hit.evidence.evidence_id for hit in before.hits)
        after_ids = tuple(hit.evidence.evidence_id for hit in after.hits)
        choices = tuple((choice.document_id, choice.version_id) for choice in after.choices)
        assert before_ids == case.before, (case.query, before_ids)
        assert (after.status, after_ids, choices) == (case.status, case.after, case.choices), (case.query, after)
        comparison.append({
            "query": case.query,
            "search": before_ids,
            "lookup": after_ids,
            "status": after.status,
            "choices": [choice.model_dump(mode="json") for choice in after.choices],
        })

    start_query = "民航法第31条"
    start = kb.lookup(SNAPSHOT_ID, LookupRequest(query=start_query, top_k=TOP_K), **pin).data
    confirmed = kb.lookup(SNAPSHOT_ID, LookupRequest(query="第31条", document_id="MHL", top_k=TOP_K), **pin).data
    hit, = start.hits
    assert hit.evidence.evidence_id == "MHL-2025-031-001" and confirmed.hits == start.hits
    relations = kb.relations(SNAPSHOT_ID, hit.evidence.clause_id, "outgoing", **pin).data
    relation, = (item for item in relations if item.to_clause_id == "MHL-2025-034")
    evidence = {eid: kb.evidence(SNAPSHOT_ID, eid, **pin).data for eid in relation.evidence_ids}
    assert evidence["MHL-2025-031-001"] == hit.evidence
    target = evidence["MHL-2025-034-001"]
    version, = kb.versions(SNAPSHOT_ID, "MHL", **pin).data
    assert target.clause_id == relation.to_clause_id and target.version == version
    assert target.article_no == "第三十四条" and target.locator.paragraph

    rule_clause = "KGZ-2022-005"
    links = kb.relations(SNAPSHOT_ID, rule_clause, "outgoing", **pin).data
    batch_ids = tuple(dict.fromkeys(identifier for link in links for identifier in link.evidence_ids))
    assert set(batch_ids) == {"KGZ-2022-005-001", "KGZ-2022-006-001", "MHL-2025-086-001"}
    batch = kb.evidence_batch(SNAPSHOT_ID, EvidenceBatchRequest(evidence_ids=batch_ids), **pin).data
    assert batch.missing_ids == ()
    assert batch.items == tuple(kb.evidence(SNAPSHOT_ID, identifier, **pin).data for identifier in batch_ids)

    print(json.dumps({
        "snapshot": snapshot.model_dump(mode="json"),
        "top_k": TOP_K,
        "comparison": comparison,
        "evidence_chain": {
            "query": start_query,
            "start_evidence_id": hit.evidence.evidence_id,
            "relation": relation.model_dump(mode="json"),
            "target_evidence": target.model_dump(mode="json"),
        },
        "batch_evidence": {
            "clause_id": rule_clause,
            "requested_ids": batch_ids,
            "returned_ids": [item.evidence_id for item in batch.items],
            "missing_ids": batch.missing_ids,
        },
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
