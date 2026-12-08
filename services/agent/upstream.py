"""Read the knowledge base and model gateway through their public endpoints."""

from dataclasses import dataclass
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from contracts import (
    Evidence,
    LookupResult,
    ModelMenu,
    ModelReply,
    SearchResult,
    Snapshot,
    SnapshotResult,
)


T = TypeVar("T", bound=BaseModel)
SERVICE_NAMES = {"kb": "知识库", "gateway": "模型网关"}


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

    def request(
        self, service: str, method: str, path: str, schema: type[T],
        *, body: dict | None = None, snapshot: Snapshot | None = None,
    ) -> T:
        base = self.kb_url if service == "kb" else self.models_url
        label = SERVICE_NAMES[service]
        headers = {"X-KB-Snapshot-SHA256": snapshot.content_sha256} if snapshot else {}
        timeout = httpx.Timeout(10 if service == "kb" else 190, connect=3)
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

    def search(self, snapshot: Snapshot, query: str) -> SearchResult:
        path = self.snapshot_path(snapshot.snapshot_id)
        body = {"query": query, "top_k": 3}
        try:
            return self.request(
                "kb", "POST", f"{path}/lookup", SnapshotResult[LookupResult],
                body=body, snapshot=snapshot,
            ).data
        except ServiceError as error:
            if error.code != "kb_route_not_found":
                raise
        return self.request(
            "kb", "POST", f"{path}/search", SnapshotResult[SearchResult],
            body={**body, "mode": "structured"}, snapshot=snapshot,
        ).data

    def get_evidence(self, snapshot: Snapshot, evidence_id: str) -> Evidence:
        path = f"{self.snapshot_path(snapshot.snapshot_id)}/evidence/{evidence_id}"
        return self.request(
            "kb", "GET", path, SnapshotResult[Evidence], snapshot=snapshot,
        ).data

    def model_menu(self) -> ModelMenu:
        return self.request("gateway", "GET", "/v1/models", ModelMenu)

    def chat(self, selected_model: str, messages: list[dict[str, str]]) -> ModelReply:
        return self.request(
            "gateway", "POST", "/v1/chat", ModelReply,
            body={"model": selected_model, "messages": messages, "temperature": 0.0},
        )
