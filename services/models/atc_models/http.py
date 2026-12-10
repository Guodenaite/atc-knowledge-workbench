"""The local HTTP adapter: GET /v1/models, POST /v1/chat, GET /health."""

import json
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError
from wsgiref.types import StartResponse, WSGIApplication, WSGIEnvironment

from .contracts import ChatRequest, GatewayError, WebQuestion, field_issues
from .service import Gateway


MAX_JSON_BYTES = 1_000_000
RequestModel = TypeVar("RequestModel", bound=BaseModel)

ERROR_STATUS = {
    "invalid_request": "400 Bad Request",
    "origin_not_allowed": "403 Forbidden",
    "route_not_found": "404 Not Found",
    "model_not_found": "404 Not Found",
    "method_not_allowed": "405 Method Not Allowed",
    "request_too_large": "413 Content Too Large",
    "unsupported_media_type": "415 Unsupported Media Type",
    "rate_limited": "429 Too Many Requests",
    "auth_failed": "502 Bad Gateway",
    "upstream_error": "502 Bad Gateway",
    "bad_response": "502 Bad Gateway",
    "missing_key": "503 Service Unavailable",
    "unavailable": "503 Service Unavailable",
    "upstream_timeout": "504 Gateway Timeout",
}

ROUTES = {"/v1/models": "GET", "/v1/chat": "POST", "/v1/web-chat": "POST", "/health": "GET"}

# The desktop webview and local previews may call the gateway; arbitrary web pages may not,
# because the gateway spends the user's API credit.
LOCAL_ORIGIN = re.compile(r"^(https?://(localhost|127\.0\.0\.1)(:\d{1,5})?|tauri://localhost|https?://tauri\.localhost)$")


def cors_headers(origin: str | None) -> list[tuple[str, str]]:
    if not origin or not LOCAL_ORIGIN.match(origin):
        return []
    return [
        ("Access-Control-Allow-Origin", origin),
        ("Vary", "Origin"),
        ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
        ("Access-Control-Allow-Headers", "Content-Type"),
    ]


def read_request(environ: WSGIEnvironment, schema: type[RequestModel]) -> RequestModel:
    content_type = environ.get("CONTENT_TYPE", "").partition(";")[0].strip().lower()
    if content_type != "application/json":
        raise GatewayError("unsupported_media_type", "请求体需使用 application/json")
    try:
        size = int(environ.get("CONTENT_LENGTH") or "0")
    except ValueError:
        raise GatewayError("invalid_request", "请求体长度无效") from None
    if size < 1:
        raise GatewayError("invalid_request", "缺少 JSON 请求体")
    if size > MAX_JSON_BYTES:
        raise GatewayError("request_too_large", f"请求体超过 {MAX_JSON_BYTES} 字节")
    try:
        return schema.model_validate_json(environ["wsgi.input"].read(size))
    except ValidationError as error:
        raise GatewayError("invalid_request", "请求字段校验失败", field_issues(error)) from None


def create_app(gateway: Gateway) -> WSGIApplication:
    def application(environ: WSGIEnvironment, start_response: StartResponse) -> list[bytes]:
        origin = environ.get("HTTP_ORIGIN")
        headers = cors_headers(origin)
        path = environ.get("PATH_INFO", "")
        method_used = environ.get("REQUEST_METHOD", "")

        if method_used == "OPTIONS" and path in ROUTES:
            start_response("204 No Content", headers + [("Content-Length", "0")])
            return [b""]

        payload: BaseModel | dict
        try:
            if origin and not headers:
                raise GatewayError("origin_not_allowed", "只接受本机桌面应用和本机页面的请求")
            method = ROUTES.get(path)
            if method is None:
                raise GatewayError("route_not_found", "找不到接口")
            if method_used != method:
                headers.append(("Allow", method))
                raise GatewayError("method_not_allowed", f"此接口支持 {method}")
            if path == "/v1/models":
                payload = gateway.list_models()
            elif path == "/v1/chat":
                payload = gateway.chat(read_request(environ, ChatRequest))
            elif path == "/v1/web-chat":
                payload = gateway.ask_web(read_request(environ, WebQuestion))
            else:
                payload = {"status": "ok"}
            status = "200 OK"
        except GatewayError as error:
            status = ERROR_STATUS.get(error.code, "500 Internal Server Error")
            payload = error.response
        except Exception:
            status = "500 Internal Server Error"
            payload = GatewayError("internal_error", "网关内部错误").response

        result = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
        body = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers.extend([("Content-Type", "application/json; charset=utf-8"), ("Content-Length", str(len(body)))])
        start_response(status, headers)
        return [body]

    return application
