from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from wsgiref.simple_server import WSGIRequestHandler, make_server
from wsgiref.validate import validator

from atc_kb import KBError, KnowledgeBase, SQLiteCatalog, SearchFilters, SearchRequest, validate_source
from atc_kb.http import create_app
from atc_kb.openapi import DIGEST_HEADER, openapi_document, source_bundle_schema
from atc_kb.store import insert_bundle


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / "examples" / "sample_bundle.json").read_bytes()


class QuietHandler(WSGIRequestHandler):
    def log_message(self, fmt, *args):
        pass


class ContractTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.catalog = SQLiteCatalog(Path(temp) / "catalog.sqlite3")
        self.snapshot = self.catalog.import_source(FIXTURE)
        self.id = self.snapshot.snapshot_id
        self.kb = KnowledgeBase(self.catalog)

    def assert_error(self, expected, operation, *args, **kwargs):
        with self.assertRaises(KBError) as raised:
            operation(*args, **kwargs)
        self.assertEqual(raised.exception.code, expected)
        return raised.exception.response.error

    def test_modes_versions_and_shared_evidence(self):
        baseline = self.kb.search(self.id, SearchRequest(mode="text", query="服务分类", top_k=3))
        structured = self.kb.search(self.id, SearchRequest(mode="structured", query="服务分类", top_k=3))
        self.assertEqual(baseline.snapshot, structured.snapshot)
        self.assertEqual(baseline.data.hits, ())
        hit, = structured.data.hits
        self.assertEqual(hit.rank, 1)
        self.assertEqual(hit.match.synonyms[0].expansion, "分为")
        self.assertEqual(hit.evidence, self.kb.evidence(self.id, "atm-v1-a3").data)

        versions = self.kb.versions(self.id, "民航法").data
        self.assertEqual([version.version_id for version in versions], ["sim-law-v2", "sim-law-v1"])
        baseline_dates = self.kb.search(self.id, SearchRequest(mode="text", query="施行", top_k=3))
        self.assertEqual(
            [row.evidence.evidence_id for row in baseline_dates.data.hits], ["law-v1-a2", "law-v2-a2"],
        )
        filter_request = SearchRequest(
            mode="structured", filters=SearchFilters(version_id="sim-law-v2", article_no="第二条")
        )
        date, = self.kb.search(self.id, filter_request).data.hits
        self.assertEqual(date.evidence.version.version_id, "sim-law-v2")
        self.assertEqual(date.evidence, self.kb.evidence(self.id, "law-v2-a2").data)

    def test_relations_are_directional_and_cite_retrievable_evidence(self):
        outgoing, = self.kb.relations(self.id, "cl-atm-v1-a3", "outgoing").data
        self.assertEqual(outgoing.to_clause_id, "cl-atm-v1-a4")
        proof, = outgoing.evidence_ids
        self.assertIn("完成设备检查", self.kb.evidence(self.id, proof).data.original_text)
        incoming, = self.kb.relations(self.id, "cl-atm-v1-a3", "incoming").data
        self.assertEqual(incoming.from_clause_id, "cl-law-v2-a1")
        candidates = self.kb.search(self.id, SearchRequest(
            mode="structured",
            filters=SearchFilters(related_to_clause_id="cl-atm-v1-a3", condition="设备检查"),
        )).data.hits
        self.assertEqual([item.evidence.evidence_id for item in candidates], ["atm-v1-a4"])
        self.assertEqual(self.kb.relations(self.id, "cl-law-v2-a2").data, ())

    def test_snapshot_binding_and_idempotence(self):
        data = json.loads(FIXTURE)
        self.assertEqual(self.catalog.import_source(json.dumps(data, sort_keys=True)), self.snapshot)
        self.assert_error("snapshot_mismatch", self.kb.snapshot, self.id, expected_sha256="0" * 64)

        data["evidence"][2]["original_text"] += "\n模拟校对说明。"
        self.assert_error("snapshot_conflict", self.catalog.import_source, json.dumps(data))
        data["snapshot_id"] = "atc-sample-v2"
        newer = self.catalog.import_source(json.dumps(data))
        self.assertNotEqual(newer.content_sha256, self.snapshot.content_sha256)
        self.assertNotEqual(
            self.kb.evidence(newer.snapshot_id, "law-v2-a2").data.original_text,
            self.kb.evidence(self.id, "law-v2-a2").data.original_text,
        )

        data["snapshot_id"] = "invalid-new-snapshot"
        data["clauses"][2]["version_id"] = "sim-law-v1"
        problem = self.assert_error("invalid_bundle", self.catalog.import_source, json.dumps(data))
        self.assertEqual(problem.issues[0].code, "evidence_identity_changed")
        self.assert_error("snapshot_not_found", self.kb.snapshot, data["snapshot_id"])

    def test_repeated_concurrent_import(self):
        other = SQLiteCatalog(self.catalog.path.with_name("concurrent.sqlite3"))
        with ThreadPoolExecutor(max_workers=3) as peers:
            self.assertEqual(list(peers.map(other.import_source, [FIXTURE] * 3)), [self.snapshot] * 3)
        self.assertEqual(other.snapshot(self.id), self.snapshot)

    def test_field_validation_unknown_reference_and_atomic_write_failure(self):
        bad = json.loads(FIXTURE)
        bad["relations"][0]["evidence_ids"] = ["bad-evidence-id"]
        problem = self.assert_error("invalid_bundle", validate_source, json.dumps(bad))
        self.assertIn(("/relations/0/evidence_ids/0", "unknown_reference"), [
            (issue.path, issue.code) for issue in problem.issues
        ])

        bad["evidence"][0]["locator"] = {}
        problem = self.assert_error("invalid_bundle", validate_source, json.dumps(bad))
        self.assertIn("/evidence/0/locator", [issue.path for issue in problem.issues])

        new = json.loads(FIXTURE)
        new["snapshot_id"] = "retry-snapshot"

        def fail_after_insert(db, bundle, snapshot):
            insert_bundle(db, bundle, snapshot)
            raise sqlite3.IntegrityError("forced failure in the write transaction")

        with patch("atc_kb.store.insert_bundle", side_effect=fail_after_insert):
            self.assert_error("storage_unavailable", self.catalog.import_source, json.dumps(new))
        self.assert_error("snapshot_not_found", self.kb.snapshot, "retry-snapshot")
        self.assertEqual(self.catalog.import_source(json.dumps(new)).snapshot_id, "retry-snapshot")
        self.assertEqual(self.kb.snapshot(self.id), self.snapshot)

    def test_alias_collision_requires_document_id(self):
        data = json.loads(FIXTURE)
        data["snapshot_id"] = "alias-check"
        data["documents"][1]["aliases"].append("民航法")
        self.catalog.import_source(json.dumps(data))
        problem = self.assert_error("ambiguous_document", self.kb.versions, "alias-check", "民航法")
        self.assertEqual([issue.message for issue in problem.issues], ["sim-atm", "sim-law"])
        self.assertEqual(len(self.kb.versions("alias-check", "sim-law").data), 2)

    def test_exported_schemas_match_runtime_models(self):
        api = openapi_document()
        self.assertEqual(json.loads((ROOT / "contracts" / "openapi.json").read_text(encoding="utf-8")), api)
        source_file = ROOT / "contracts" / "source-bundle.schema.json"
        self.assertEqual(json.loads(source_file.read_text(encoding="utf-8")), source_bundle_schema())

        def check_refs(value):
            if isinstance(value, list):
                for item in value:
                    check_refs(item)
            if isinstance(value, dict):
                if "$ref" in value:
                    node = api
                    for part in value["$ref"].removeprefix("#/").split("/"):
                        node = node[part]
                for item in value.values():
                    check_refs(item)

        check_refs(api)

    def test_http_adapter_matches_python_and_exposes_miss_and_errors(self):
        with make_server("127.0.0.1", 0, validator(create_app(self.kb)), handler_class=QuietHandler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            root = f"http://127.0.0.1:{server.server_port}"
            base = f"/v1/snapshots/{self.id}"

            def call(path, *, body=None, expected=200, sha=None):
                headers = {DIGEST_HEADER: sha or self.snapshot.content_sha256}
                raw = None
                if body is not None:
                    headers["Content-Type"] = "application/json"
                    raw = json.dumps(body).encode("utf-8")
                try:
                    response = urlopen(Request(root + path, data=raw, headers=headers), timeout=4)
                except HTTPError as error:
                    response = error
                with response:
                    payload = json.load(response)
                    self.assertEqual(response.status, expected, payload)
                    self.assertEqual(response.headers.get_content_type(), "application/json")
                    return payload

            try:
                self.assertEqual(call(base), self.snapshot.model_dump(mode="json"))
                args = {"mode": "structured", "query": "服务分类", "top_k": 3}
                response = call(base + "/search", body=args)
                self.assertEqual(response, self.kb.search(self.id, SearchRequest(**args)).model_dump(mode="json"))
                self.assertEqual(call(base + "/evidence/atm-v1-a3")["data"], response["data"]["hits"][0]["evidence"])
                versions = call(base + "/versions?" + urlencode({"document": "民航法"}))["data"]
                self.assertEqual([row["version_id"] for row in versions], ["sim-law-v2", "sim-law-v1"])
                linked, = call(base + "/clauses/cl-atm-v1-a3/relations?direction=outgoing")["data"]
                self.assertEqual(linked["evidence_ids"], ["atm-v1-a4"])
                self.assertEqual(call(base + "/search", body={**args, "mode": "text"})["data"]["hits"], [])
                reject = call(base + "/search", body={**args, "mode": "text", "filters": {"version_id": "sim-law-v2"}},
                              expected=400)
                self.assertEqual(reject["error"]["code"], "invalid_request")
                self.assertEqual(call(base + "/evidence/no-such", expected=404)["error"]["code"],
                                 "evidence_not_found")
                self.assertEqual(call("/v1/snapshots/no-such", expected=404)["error"]["code"], "snapshot_not_found")
                self.assertEqual(call(base, sha="0" * 64, expected=409)["error"]["code"], "snapshot_mismatch")
                self.assertEqual(call(base + "/search", expected=405)["error"]["code"], "method_not_allowed")
                self.assertEqual(call("/openapi.json"), openapi_document())
            finally:
                server.shutdown()
                worker.join(timeout=4)
