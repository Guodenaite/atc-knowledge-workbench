"""The local HTTP adapter for the same typed query service."""

import json
import sqlite3
from typing import TypeVar, cast
from urllib.parse import parse_qsl
from wsgiref.types import WSGIApplication, WSGIEnvironment, StartResponse

from pydantic import BaseModel, ValidationError

from .contracts import Direction, EvidenceBatchRequest, KBError, LookupRequest, SearchRequest, field_issues
from .openapi import MAX_JSON_BYTES, openapi_document
from .service import KnowledgeBase


ERROR_STATUS = {
    "invalid_request": "400 Bad Request",
    "route_not_found": "404 Not Found",
    "snapshot_not_found": "404 Not Found",
    "document_not_found": "404 Not Found",
    "evidence_not_found": "404 Not Found",
    "clause_not_found": "404 Not Found",
    "method_not_allowed": "405 Method Not Allowed",
    "snapshot_mismatch": "409 Conflict",
    "ambiguous_document": "409 Conflict",
    "request_too_large": "413 Content Too Large",
    "unsupported_media_type": "415 Unsupported Media Type",
    "invalid_catalog": "503 Service Unavailable",
    "storage_unavailable": "503 Service Unavailable",
}


def query_params(environ: WSGIEnvironment, allowed: set[str]) -> dict[str, str]:
    try:
        pairs = parse_qsl(environ.get("QUERY_STRING", ""), keep_blank_values=True, errors="strict", max_num_fields=8)
    except ValueError:
        raise KBError("invalid_request", "查询参数无法解析") from None
    params = dict(pairs)
    if len(pairs) != len(params) or params.keys() - allowed:
        raise KBError("invalid_request", "查询参数重复或不属于此接口")
    return params


QueryRequest = TypeVar("QueryRequest", bound=BaseModel)


def read_query(environ: WSGIEnvironment, model: type[QueryRequest]) -> QueryRequest:
    content_type = environ.get("CONTENT_TYPE", "").partition(";")[0].strip().lower()
    if content_type != "application/json":
        raise KBError("unsupported_media_type", "检索请求体需使用 application/json")
    try:
        size = int(environ.get("CONTENT_LENGTH", "0"))
    except ValueError:
        raise KBError("invalid_request", "请求体长度无效") from None
    if size < 1:
        raise KBError("invalid_request", "检索请求缺少 JSON 请求体")
    if size > MAX_JSON_BYTES:
        raise KBError("request_too_large", f"检索请求体超过 {MAX_JSON_BYTES} 字节")
    data = environ["wsgi.input"].read(size)
    try:
        return model.model_validate_json(data, strict=True)
    except ValidationError as error:
        raise KBError("invalid_request", "检索请求字段校验失败", field_issues(error)) from None


def resolve_route(raw_path: str) -> tuple[str, str, str]:
    try:
        path = raw_path.encode("latin-1").decode("utf-8")
    except UnicodeDecodeError:
        raise KBError("invalid_request", "路径编码无效") from None
    if path == "/openapi.json":
        return "openapi", "", ""
    parts = path.split("/")
    if len(parts) < 4 or parts[:3] != ["", "v1", "snapshots"] or not parts[3]:
        raise KBError("route_not_found", "找不到接口")

    snapshot_id = parts[3]
    match parts[4:]:
        case []:
            return "snapshot", snapshot_id, ""
        case ["search"]:
            return "search", snapshot_id, ""
        case ["lookup"]:
            return "lookup", snapshot_id, ""
        case ["evidence-batch"]:
            return "evidence_batch", snapshot_id, ""
        case ["versions"]:
            return "versions", snapshot_id, ""
        case ["evidence", evidence_id] if evidence_id:
            return "evidence", snapshot_id, evidence_id
        case ["clauses", clause_id, "relations"] if clause_id:
            return "relations", snapshot_id, clause_id
        case _:
            raise KBError("route_not_found", "找不到接口")


def process(
    kb: KnowledgeBase, route: str, snapshot_id: str, resource_id: str, environ: WSGIEnvironment,
) -> BaseModel | dict:
    expected_sha256 = environ.get("HTTP_X_KB_SNAPSHOT_SHA256")
    if route == "versions":
        params = query_params(environ, {"document"})
        return kb.versions(snapshot_id, params.get("document", ""), expected_sha256=expected_sha256)
    if route == "relations":
        params = query_params(environ, {"direction"})
        return kb.relations(
            snapshot_id, resource_id, cast(Direction, params.get("direction", "both")),
            expected_sha256=expected_sha256,
        )

    query_params(environ, set())
    if route == "search":
        return kb.search(snapshot_id, read_query(environ, SearchRequest), expected_sha256=expected_sha256)
    if route == "lookup":
        return kb.lookup(snapshot_id, read_query(environ, LookupRequest), expected_sha256=expected_sha256)
    if route == "evidence_batch":
        return kb.evidence_batch(snapshot_id, read_query(environ, EvidenceBatchRequest), expected_sha256=expected_sha256)
    if route == "evidence":
        return kb.evidence(snapshot_id, resource_id, expected_sha256=expected_sha256)
    if route == "snapshot":
        return kb.snapshot(snapshot_id, expected_sha256=expected_sha256)
    return openapi_document()


def create_app(kb: KnowledgeBase) -> WSGIApplication:
    def application(environ: WSGIEnvironment, start_response: StartResponse) -> list[bytes]:
        headers: list[tuple[str, str]] = []
        try:
            route, snapshot_id, resource_id = resolve_route(environ.get("PATH_INFO", ""))
            method = "POST" if route in {"search", "lookup", "evidence_batch"} else "GET"
            if environ.get("REQUEST_METHOD") != method:
                headers.append(("Allow", method))
                raise KBError("method_not_allowed", f"此接口支持 {method}")
            payload = process(kb, route, snapshot_id, resource_id, environ)
            status = "200 OK"
        except KBError as error:
            status = ERROR_STATUS.get(error.code, "500 Internal Server Error")
            payload = error.response if error.code in ERROR_STATUS else KBError("internal_error", "查询失败").response
        except sqlite3.Error:
            status = ERROR_STATUS["storage_unavailable"]
            payload = KBError("storage_unavailable", "知识库目录当前不可读取").response

        result = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        body = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers.extend([("Content-Type", "application/json; charset=utf-8"), ("Content-Length", str(len(body)))])
        start_response(status, headers)
        return [body]

    return application
