"""Compare the two Agent modes against the v2 snapshot and the mock gateway."""

import argparse
import json
from pathlib import Path

import httpx


SNAPSHOT = "atc-role1-full-20261208-v2"
RELATED = "民航法第31条及其关联条款分别有什么规定？"
RELATED_EVIDENCE = "MHL-2025-034-001"


def check_session(session: dict) -> None:
    evidence_ids = {record["evidence_id"] for record in session["evidence"]}
    nodes = {node["id"] for node in session["graph"]["nodes"]}
    assert session["snapshot_id"] == SNAPSHOT
    assert session["source"] == session["actual_model"] == "mock"
    for row in session["answers"] + session["events"] + session["graph"]["edges"]:
        assert set(row["evidence_ids"]) <= evidence_ids
    for edge in session["graph"]["edges"]:
        assert {edge["from"], edge["to"]} <= nodes
        assert edge["status"] != "confirmed" or edge["evidence_ids"]
    events = [event["type"] for event in session["events"]]
    assert events.count("follow_up") == session["followup_count"] <= 1
    if any(event["type"] == "search" and event["evidence_ids"] for event in session["events"]):
        assert events.index("verify_evidence") < events.index("model_call")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent-url", default="http://127.0.0.1:8767")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    with httpx.Client(trust_env=False, timeout=25) as client:
        def ask(question: str, enable: bool = False) -> dict:
            response = client.post(args.agent_url.rstrip("/") + "/v1/agent/chat", json={
                "question": question, "selected_model": "mock",
                "snapshot_id": SNAPSHOT, "enable_followup": enable,
            })
            response.raise_for_status()
            session = response.json()
            check_session(session)
            return session

        first = ask("空管规则如何划分空中交通管制服务？")
        disabled = ask(RELATED)
        enabled = ask(RELATED, True)
        clarification = ask("这个机场是运输机场还是通用机场？", True)
        ambiguous = ask("第31条？", True)
        ambiguous_in_context = ask("手写记录只留了第３１条。这条是哪份文件里的？", True)
        named_in_context = ask("材料里引用了空管规则的第三十一条，请帮我定位原文。")
        missing = ask("火星种了多少红色土豆？", True)
        version = ask("新版民航法在文件版本中明确的生效日期是什么？", True)
        capped = ask(RELATED + "空管规则第5条及其关联条款分别有什么规定？", True)
        natural = ask("请查阅空管规则，指出哪条正文提到区域管制服务？")
        long_topic = ask("我想弄清空管规则里的机场、进近和区域管制服务分别如何划分")
        empty_first = ask("空管规则 区域管制工作概念")
        topical_retry = ask("空管规则 区域管制工作概念", True)
        weak_first = ask("空管规则 规定 预案协调机制")
        weak_retry = ask("空管规则 规定 预案协调机制", True)
        airspace = ask("请查空管规则，怎样划设空域？")
        effective = ask("请核对版本，2025 年修订的民航法哪天开始施行？")
        compact_retry = ask("民航法 应急准备义务", True)
        unmatched_compound = ask("民航法 区域管制服务", True)
        no_exact_article = ask("民航法第999条？", True)
        exact_version = ask("请查询2022年修正版空管规则第６条", True)
        wrong_version = ask("空管规则2020年修正版第六条", True)

        selection = ambiguous_in_context["answers"][0]["clarification"]
        choice, = (item for item in selection["choices"] if item["document_id"] == "MHL")
        endpoint = args.agent_url.rstrip("/") + "/v1/agent/clarify"
        clarify_request = {
            "question": ambiguous_in_context["answers"][0]["subquestion"], "selected_model": "mock",
            "snapshot_id": SNAPSHOT, "content_sha256": ambiguous_in_context["content_sha256"],
            "previous_run_id": ambiguous_in_context["run_id"], "subquestion_index": selection["subquestion_index"],
            "document_id": choice["document_id"], "version_id": choice["version_id"],
        }
        reply = client.post(endpoint, json=clarify_request)
        reply.raise_for_status()
        continued = reply.json()
        check_session(continued)

        for overrides, status, code in (
            ({"version_id": "OTHER"}, 422, "invalid_clarification_choice"),
            ({"content_sha256": "0" * 64}, 409, "clarification_snapshot_changed"),
        ):
            rejected = client.post(endpoint, json={**clarify_request, **overrides})
            assert rejected.status_code == status and rejected.json()["error"]["code"] == code

    assert first["followup_count"] == disabled["followup_count"] == 0
    assert disabled["content_sha256"] == enabled["content_sha256"]
    assert disabled["answers"][0]["status"] == "insufficient"
    assert RELATED_EVIDENCE not in disabled["answers"][0]["evidence_ids"]
    assert enabled["followup_count"] == 1
    assert RELATED_EVIDENCE in enabled["answers"][0]["evidence_ids"]
    assert any(edge["relation"] == "主题关联" and RELATED_EVIDENCE in edge["evidence_ids"]
               for edge in enabled["graph"]["edges"])
    assert clarification["answers"][0]["status"] == ambiguous["answers"][0]["status"] == "needs_input"
    assert clarification["followup_count"] == ambiguous["followup_count"] == missing["followup_count"] == 0
    assert missing["answers"][0]["status"] == "insufficient"
    assert version["followup_count"] == 1
    assert "MHL-2025-262-001" in version["answers"][0]["evidence_ids"]
    assert len(capped["answers"]) == 2 and capped["followup_count"] == 1
    assert "KGZ-2022-006-001" in natural["answers"][0]["evidence_ids"]
    assert natural["events"][0]["query"] == "空管规则 区域管制服务"
    assert "KGZ-2022-006-001" in long_topic["events"][0]["evidence_ids"]
    assert empty_first["followup_count"] == 0 and not empty_first["evidence"]
    assert topical_retry["events"][0] == empty_first["events"][0]
    retry, = (entry for entry in topical_retry["events"] if entry["type"] == "follow_up")
    assert retry["action"] == "search" and retry["query"] != retry["first_pass_query"]
    assert retry["query"].startswith("空管规则 ") and topical_retry["followup_count"] == 1
    assert "KGZ-2022-006-001" in retry["evidence_ids"]
    assert weak_first["events"][0]["weak_matches"] and not weak_first["answers"][0]["evidence_ids"]
    weak_decision, = (entry for entry in weak_retry["events"] if entry["type"] == "followup_decision")
    assert weak_decision["reason"] == "weak_initial_lookup" and weak_retry["followup_count"] == 1
    assert "KGZ-2022-031-001" in weak_retry["answers"][0]["evidence_ids"]
    airspace_search, = (entry for entry in airspace["events"] if entry["type"] == "search")
    assert {"划设", "空域"} <= set(airspace_search["query"].split())
    assert airspace_search["evidence_ids"][0] == "KGZ-2022-079-001"
    effective_search, = (entry for entry in effective["events"] if entry["type"] == "search")
    assert effective_search["version_id"] == "MHL-2025" and effective_search["evidence_ids"][0] == "MHL-2025-262-001"
    compact_event, = (entry for entry in compact_retry["events"] if entry["type"] == "follow_up")
    assert compact_event["query"] == "民航法 应急" and "MHL-2025-173-001" in compact_event["evidence_ids"]
    assert unmatched_compound["followup_count"] == 0 and not unmatched_compound["answers"][0]["evidence_ids"]
    assert no_exact_article["followup_count"] == 0 and not no_exact_article["evidence"]
    assert {"KGZ-2022"} == {entry["version"]["version_id"] for entry in exact_version["evidence"]}
    assert not wrong_version["evidence"] and wrong_version["followup_count"] == 0
    assert continued["answers"][0]["evidence_ids"] == ["MHL-2025-031-001"]
    assert continued["resumed_from"]["run_id"] == ambiguous_in_context["run_id"]
    assert ambiguous_in_context["answers"][0]["status"] == "needs_input"
    assert named_in_context["answers"][0]["evidence_ids"] == ["KGZ-2022-031-001"]

    if args.output_dir:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for name, session in {
            "single-pass": first, "followup-off": disabled, "followup-on": enabled,
            "needs-input": clarification, "insufficient": missing, "version-followup": version,
            "natural-query": natural, "long-topic-query": long_topic,
            "topical-retry-off": empty_first, "topical-retry-on": topical_retry,
            "weak-retry-off": weak_first, "weak-retry-on": weak_retry,
            "airspace-keywords": airspace, "effective-date-query": effective,
            "compact-retry": compact_retry, "unmatched-compound": unmatched_compound,
            "explicit-version": exact_version, "missing-version": wrong_version,
            "ambiguous-article": ambiguous_in_context, "clarify-request": clarify_request, "clarify-result": continued,
        }.items():
            (args.output_dir / f"{name}.json").write_text(
                json.dumps(session, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
            )

    print(json.dumps({
        "snapshot_id": SNAPSHOT, "model": "mock", "followup_off": disabled["followup_count"],
        "followup_on": enabled["followup_count"], "new_evidence": RELATED_EVIDENCE,
        "version_followup": version["followup_count"], "needs_input": clarification["answers"][0]["status"],
        "insufficient": missing["answers"][0]["status"], "capped_two_questions": capped["followup_count"],
        "natural_query": natural["events"][0]["query"],
        "clarified_evidence": continued["answers"][0]["evidence_ids"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
