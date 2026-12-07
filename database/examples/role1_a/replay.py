"""Replay the first handoff sample using the public Python interface."""

import argparse
import json
from pathlib import Path

from atc_kb import KnowledgeBase, SQLiteCatalog, SearchFilters, SearchRequest, SearchResponse


SNAPSHOT_ID = "atc-role1-a-v1"
SNAPSHOT_SHA256 = "35ca1d81e6ca63ef16f6ff05bb2086ba770abbe108f2ab12671bbaa60b2b8249"


def evidence_ids(response: SearchResponse) -> list[str]:
    return [hit.evidence.evidence_id for hit in response.data.hits]


def main() -> None:
    parser = argparse.ArgumentParser(description="复跑 1 号 A 阶段条款样例")
    parser.add_argument("--db", type=Path, default=Path(__file__).with_name("catalog.sqlite3"))
    kb = KnowledgeBase(SQLiteCatalog(parser.parse_args().db))
    pin = {"expected_sha256": SNAPSHOT_SHA256}
    snapshot = kb.snapshot(SNAPSHOT_ID, **pin)

    query = "空管规则 区域管制服务"
    top_k = 3
    baseline = kb.search(SNAPSHOT_ID, SearchRequest(mode="text", query=query, top_k=top_k), **pin)
    structured = kb.search(SNAPSHOT_ID, SearchRequest(mode="structured", query=query, top_k=top_k), **pin)
    assert evidence_ids(baseline) == ["KGZ-2022-006-001"]
    assert evidence_ids(structured) == ["KGZ-2022-006-001", "KGZ-2022-004-001", "KGZ-2022-005-001"]
    classification = kb.evidence(SNAPSHOT_ID, "KGZ-2022-006-001", **pin).data
    assert structured.data.hits[0].evidence == baseline.data.hits[0].evidence == classification

    version, = kb.versions(SNAPSHOT_ID, "民用航空法", **pin).data
    effective = kb.search(SNAPSHOT_ID, SearchRequest(
        mode="structured", query="施行",
        filters=SearchFilters(version_id=version.version_id, article_no="第二百六十二条"),
    ), **pin)
    assert evidence_ids(effective) == ["MHL-2025-262-001"]
    effective_evidence = kb.evidence(SNAPSHOT_ID, "MHL-2025-262-001", **pin).data
    assert effective.data.hits[0].evidence == effective_evidence

    related = kb.relations(SNAPSHOT_ID, "KGZ-2022-005", "outgoing", **pin).data
    assert {relation.to_clause_id for relation in related} == {"KGZ-2022-006", "MHL-2025-086"}
    for relation in related:
        evidence = [kb.evidence(SNAPSHOT_ID, evidence_id, **pin).data for evidence_id in relation.evidence_ids]
        assert {item.clause_id for item in evidence} == {relation.from_clause_id, relation.to_clause_id}

    report = {
        "snapshot": snapshot.model_dump(mode="json"),
        "search": {
            "query": query,
            "top_k": top_k,
            "text": evidence_ids(baseline),
            "structured": evidence_ids(structured),
        },
        "effective_date_evidence": {
            "evidence_id": effective_evidence.evidence_id,
            "effective_on": version.effective_on.isoformat(),
            "locator": effective_evidence.locator.paragraph,
        },
        "related": [relation.model_dump(mode="json") for relation in related],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
