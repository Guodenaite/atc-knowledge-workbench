"""Run paired development cases with and without one Agent follow-up."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from time import perf_counter

import httpx


SNAPSHOT = "atc-role1-full-20261208-v2"
CASES = (
    ("direct", "民航法第262条的施行日期是什么，请直接回答日期。"),
    ("related", "民航法第31条及其关联条款中，无人驾驶航空器生产机构应为产品设置什么识别码？"),
    ("unresolved", "民航法第262条及其关联条款中是否规定了航班延误的补偿标准？"),
)
DATE_REF = "MHL-2025-262-001"
RELATED_REF = "MHL-2025-034-001"


def save_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ask(client: httpx.Client, endpoint: str, settings: dict, question: str, enabled: bool) -> dict:
    request = {**settings, "question": question, "enable_followup": enabled}
    started = perf_counter()
    try:
        reply = client.post(endpoint, json=request)
    except httpx.RequestError as error:
        return {"request": request, "http_status": None, "error": str(error)}
    result = {
        "request": request, "http_status": reply.status_code,
        "client_elapsed_ms": round((perf_counter() - started) * 1000),
    }
    try:
        body = reply.json()
    except ValueError:
        return {**result, "error": "Response did not contain JSON"}
    if reply.status_code == 200 and (not isinstance(body, dict) or not isinstance(body.get("metrics"), dict)):
        return {**result, "response": body, "error": "Response lacks Agent session metrics"}
    return {**result, "response": body}


def refs(session: dict) -> set[str]:
    return {key for answer in session["answers"] for key in answer["evidence_ids"]}


def check_pair(case: str, off: dict, on: dict, expected_snapshot: str) -> list[str]:
    errors = []
    if any("error" in mode for mode in (off, on)):
        return [mode["error"] for mode in (off, on) if "error" in mode]
    if off["http_status"] != 200 or on["http_status"] != 200:
        return [f"HTTP calls failed: off={off['http_status']}, on={on['http_status']}"]
    off, on = off["response"], on["response"]
    for field in ("snapshot_id", "content_sha256", "selected_model", "actual_model", "source", "question"):
        if off[field] != on[field]:
            errors.append(f"Paired values differ for {field}")
    if any(result["snapshot_id"] != expected_snapshot for result in (off, on)):
        errors.append("Unexpected knowledge snapshot")
    if off["metrics"]["retrieval_top_k"] != on["metrics"]["retrieval_top_k"]:
        errors.append("Retrieval top_k differs")
    if off["metrics"]["model_temperature"] != on["metrics"]["model_temperature"]:
        errors.append("Model temperature differs")
    first_pass = [
        [(event["message"], event["evidence_ids"]) for event in mode["events"] if event["type"] == "search"]
        for mode in (off, on)
    ]
    if first_pass[0] != first_pass[1]:
        errors.append("Initial retrieval differs between the two modes")
    for result in (off, on):
        ids = {item["evidence_id"] for item in result["evidence"]}
        rows = result["answers"] + result["events"] + result["graph"]["edges"]
        if any(not set(row["evidence_ids"]) <= ids for row in rows):
            errors.append("A response reference does not resolve to session evidence")
        if sum(event["type"] == "model_call" for event in result["events"]) != result["metrics"]["model_calls"]:
            errors.append("Model-call count does not match events")
    if off["followup_count"] != 0 or on["followup_count"] != int(case != "direct"):
        errors.append("Unexpected follow-up budget use")
    if case == "direct":
        if any(DATE_REF not in refs(result) for result in (off, on)):
            errors.append("Direct case is missing the original date clause")
        if off["source"] == "live" and any(
            result["answers"][0]["status"] != "supported"
            or not re.search(r"2026\s*[年./-]\s*0?7\s*[月./-]\s*0?1", result["answers"][0]["text"])
            for result in (off, on)
        ):
            errors.append("Real-model date answer does not match the reference")
    elif case == "related":
        if RELATED_REF in refs(off) or RELATED_REF not in refs(on):
            errors.append("Related clause should appear only after follow-up")
        if off["answers"][0]["status"] != "insufficient":
            errors.append("The first pass should report the missing related clause")
        if off["source"] == "live" and (
            on["answers"][0]["status"] != "supported" or "唯一产品识别码" not in on["answers"][0]["text"]
        ):
            errors.append("Real-model follow-up answer does not match the reference")
    elif any(result["answers"][0]["status"] != "insufficient" for result in (off, on)):
        errors.append("Unresolved case should remain insufficient")
    return errors


def gateway_records(path: Path | None) -> dict:
    if path is None:
        return {}
    records = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            row = json.loads(line)
            records[row["call_id"]] = {
                key: row[key] for key in ("returned_upstream_model", "latency_ms", "ok") if key in row
            }
    return records


def stats(record: dict, gateway: dict) -> dict:
    if record["http_status"] != 200 or "error" in record:
        return {"http_status": record["http_status"]}
    session = record["response"]
    event_ids = [event["call_id"] for event in session["events"] if event["type"] == "model_call"]
    return {
        "http_status": 200,
        "run_id": session["run_id"],
        "snapshot_id": session["snapshot_id"],
        "content_sha256": session["content_sha256"],
        "actual_model": session["actual_model"],
        "source": session["source"],
        "followup_count": session["followup_count"],
        **session["metrics"],
        "client_elapsed_ms": record["client_elapsed_ms"],
        "gateway_calls": [{"call_id": key, **gateway.get(key, {})} for key in event_ids],
        "answers": [
            {key: row[key] for key in ("subquestion", "status", "evidence_ids")}
            for row in session["answers"]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent-url", default="http://127.0.0.1:8767")
    parser.add_argument("--model", default="mock")
    parser.add_argument("--snapshot", default=SNAPSHOT)
    parser.add_argument("--gateway-log", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    settings = {"selected_model": args.model, "snapshot_id": args.snapshot}
    endpoint = args.agent_url.rstrip("/") + "/v1/agent/chat"
    results = []

    with httpx.Client(trust_env=False, timeout=httpx.Timeout(420, connect=5)) as client:
        for case, question in CASES:
            off = ask(client, endpoint, settings, question, False)
            on = ask(client, endpoint, settings, question, True)
            save_json(args.output_dir / f"{case}-off.json", off)
            save_json(args.output_dir / f"{case}-on.json", on)
            results.append((case, question, off, on))

    gateway = gateway_records(args.gateway_log)
    report = {
        "purpose": "development smoke comparison",
        "utc": datetime.now(timezone.utc).isoformat(),
        "settings": settings,
        "pairs": [],
    }
    rows = []
    for case, question, off, on in results:
        before, after = stats(off, gateway), stats(on, gateway)
        errors = check_pair(case, off, on, args.snapshot)
        versions = {
            item["returned_upstream_model"]
            for mode in (before, after) for item in mode.get("gateway_calls", [])
            if item.get("returned_upstream_model")
        }
        if len(versions) > 1:
            errors.append("Gateway logs show different upstream model versions")
        if args.gateway_log and any(
            call.get("ok") is not True for mode in (before, after) for call in mode.get("gateway_calls", [])
        ):
            errors.append("Missing successful gateway log for a model call")
        report["pairs"].append({"case": case, "question": question, "off": before, "on": after, "checks": errors})
        for enabled, mode in ((False, before), (True, after)):
            answers = mode.get("answers", [])
            rows.append({
                "case": case, "followup_enabled": enabled, "http_status": mode["http_status"],
                "actual_model": mode.get("actual_model"), "snapshot_id": mode.get("snapshot_id"),
                "answers": ";".join(answer["status"] for answer in answers),
                "evidence_ids": ";".join(key for answer in answers for key in answer["evidence_ids"]),
                "followup_count": mode.get("followup_count"), "kb_requests": mode.get("kb_requests"),
                "model_calls": mode.get("model_calls"), "elapsed_ms": mode.get("elapsed_ms"),
                "checks": ";".join(errors),
            })

    pinned = {
        (mode["snapshot_id"], mode["content_sha256"], mode["actual_model"])
        for pair in report["pairs"] for mode in (pair["off"], pair["on"]) if "snapshot_id" in mode
    }
    upstream_versions = sorted({
        call["returned_upstream_model"]
        for pair in report["pairs"] for mode in (pair["off"], pair["on"]) for call in mode.get("gateway_calls", [])
        if call.get("returned_upstream_model")
    })
    report["gateway_upstream_models"] = upstream_versions
    report["all_cases_use_same_snapshot_and_model"] = len(pinned) == 1
    report["passed"] = (
        report["all_cases_use_same_snapshot_and_model"]
        and len(upstream_versions) <= 1
        and all(not pair["checks"] for pair in report["pairs"])
    )
    save_json(args.output_dir / "comparison.json", report)
    with (args.output_dir / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(json.dumps(row, ensure_ascii=False))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
