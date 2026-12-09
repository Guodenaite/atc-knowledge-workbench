"""Read the knowledge base and model gateway through their public endpoints."""

from collections import Counter
from dataclasses import dataclass, field
from typing import TypeVar
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ValidationError

from contracts import (
    Evidence,
    EvidenceBatch,
    LookupResult,
    ModelMenu,
    ModelReply,
    Relation,
    SearchResult,
    Snapshot,
    SnapshotResult,
    Version,
)


T = TypeVar("T", bound=BaseModel)
SERVICE_NAMES = {"kb": "知识库", "gateway": "模型网关"}
SEARCH_TOP_K = 3
MODEL_TEMPERATURE = 0.0


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Upstreams:
    client: httpx.Client
    kb_url: str
    models_url: str
    request_counts: Counter[str] = field(default_factory=Counter, init=False, repr=False, compare=False)

    def request(
        self, service: str, method: str, path: str, schema: type[T],
        *, body: dict | None = None, snapshot: Snapshot | None = None,
    ) -> T:
        base = self.kb_url if service == "kb" else self.models_url
        label = SERVICE_NAMES[service]
        headers = {"X-KB-Snapshot-SHA256": snapshot.content_sha256} if snapshot else {}
        timeout = httpx.Timeout(10 if service == "kb" else 190, connect=3)
        counts = self.request_counts
        counts[f"{service}_requests"] += 1
        if method == "POST" and service == "kb" and path.endswith(("/lookup", "/search")):
            counts[path.rsplit("/", 1)[-1] + "_requests"] += 1
        if service == "gateway" and method == "POST" and path == "/v1/chat":
            counts["model_calls"] += 1
        try:
            response = self.client.request(
                method, base + path, json=body, headers=headers, timeout=timeout,
            )
        except httpx.TimeoutException as error:
            raise ServiceError(504, f"{service}_timeout", f"{label}请求超时。") from error
        except httpx.RequestError as error:
            raise ServiceError(503, f"{service}_unreachable", f"无法连接{label}。") from error

        try:
            payload = response.json()
        except ValueError:
            payload = None
        if response.is_error:
            details = payload.get("error") if isinstance(payload, dict) else None
            details = details if isinstance(details, dict) else {}
            code = details.get("code") or "error"
            message = details.get("message") or f"{label}请求失败。"
            status = response.status_code if response.status_code in {404, 409, 503, 504} else 502
            raise ServiceError(status, f"{service}_{code}", message)

        try:
            result = schema.model_validate(payload)
        except ValidationError as error:
            raise ServiceError(502, f"{service}_invalid_response", f"{label}返回格式无法识别。") from error
        if snapshot and result.snapshot != snapshot:
            raise ServiceError(502, "kb_snapshot_mismatch", "知识库返回了不同的快照或内容摘要。")
        return result

    @staticmethod
    def snapshot_path(snapshot_id: str) -> str:
        return f"/v1/snapshots/{snapshot_id}"

    def get_snapshot(self, snapshot_id: str) -> Snapshot:
        snapshot = self.request("kb", "GET", self.snapshot_path(snapshot_id), Snapshot)
        if snapshot.snapshot_id != snapshot_id:
            raise ServiceError(502, "kb_snapshot_mismatch", "知识库返回了不同的快照。")
        return snapshot

    def search(self, snapshot: Snapshot, query: str, *, document_id: str | None = None,
               version_id: str | None = None) -> SearchResult:
        path = self.snapshot_path(snapshot.snapshot_id)
        body = {"query": query, "top_k": SEARCH_TOP_K}
        filters = {key: value for key, value in (("document_id", document_id), ("version_id", version_id)) if value}
        try:
            return self.request(
                "kb", "POST", f"{path}/lookup", SnapshotResult[LookupResult],
                body={**body, **filters}, snapshot=snapshot,
            ).data
        except ServiceError as error:
            if error.code != "kb_route_not_found":
                raise
        return self.request(
            "kb", "POST", f"{path}/search", SnapshotResult[SearchResult],
            body={**body, "mode": "structured", "filters": filters}, snapshot=snapshot,
        ).data

    def get_evidence(self, snapshot: Snapshot, evidence_id: str) -> Evidence:
        path = f"{self.snapshot_path(snapshot.snapshot_id)}/evidence/{evidence_id}"
        return self.request(
            "kb", "GET", path, SnapshotResult[Evidence], snapshot=snapshot,
        ).data

    def get_evidence_batch(self, snapshot: Snapshot, ids: list[str]) -> EvidenceBatch:
        items: list[Evidence] = []
        missing: list[str] = []
        for start in range(0, len(ids), 100):
            requested = ids[start:start + 100]
            try:
                result = self.request(
                    "kb", "POST", f"{self.snapshot_path(snapshot.snapshot_id)}/evidence-batch",
                    SnapshotResult[EvidenceBatch], body={"evidence_ids": requested}, snapshot=snapshot,
                ).data
            except ServiceError as error:
                if error.code != "kb_route_not_found":
                    raise
                result = self._get_evidence_one_by_one(snapshot, requested)
            reported = [item.evidence_id for item in result.items] + result.missing_ids
            if sorted(reported) != sorted(requested):
                raise ServiceError(502, "kb_evidence_mismatch", "知识库回查的证据编号与请求不符。")
            items.extend(result.items)
            missing.extend(result.missing_ids)
        return EvidenceBatch(items=items, missing_ids=missing)

    def _get_evidence_one_by_one(self, snapshot: Snapshot, ids: list[str]) -> EvidenceBatch:
        items = []
        missing = []
        for evidence_id in ids:
            try:
                items.append(self.get_evidence(snapshot, evidence_id))
            except ServiceError as error:
                if error.code != "kb_evidence_not_found":
                    raise
                missing.append(evidence_id)
        return EvidenceBatch(items=items, missing_ids=missing)

    def relations(self, snapshot: Snapshot, clause_id: str) -> list[Relation]:
        return self.request(
            "kb", "GET", f"{self.snapshot_path(snapshot.snapshot_id)}/clauses/{clause_id}/relations?direction=outgoing",
            SnapshotResult[list[Relation]], snapshot=snapshot,
        ).data

    def versions(self, snapshot: Snapshot, document: str) -> list[Version]:
        query = urlencode({"document": document})
        try:
            return self.request(
                "kb", "GET", f"{self.snapshot_path(snapshot.snapshot_id)}/versions?{query}",
                SnapshotResult[list[Version]], snapshot=snapshot,
            ).data
        except ServiceError as error:
            if error.code != "kb_document_not_found":
                raise
            return []

    def model_menu(self) -> ModelMenu:
        return self.request("gateway", "GET", "/v1/models", ModelMenu)

    def chat(self, selected_model: str, messages: list[dict[str, str]]) -> ModelReply:
        return self.request(
            "gateway", "POST", "/v1/chat", ModelReply,
            body={"model": selected_model, "messages": messages, "temperature": MODEL_TEMPERATURE},
        )
