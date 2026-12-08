"""Local HTTP entry point for the desktop session."""

import os

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from contracts import ChatRequest
from upstream import ServiceError, Upstreams
from workflow import workflow

app = FastAPI(title="空管知识工作台 · 会话接口", version="0.2.0")


def error_response(
    status: int, code: str, message: str, issues: list[dict[str, str]]
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "issues": issues}},
    )


@app.exception_handler(RequestValidationError)
async def request_error(_: Request, error: RequestValidationError) -> JSONResponse:
    issues = [
        {
            "path": "/" + "/".join(str(part) for part in item["loc"][1:]),
            "code": item["type"],
            "message": item["msg"],
        }
        for item in error.errors()
    ]
    return error_response(422, "invalid_request", "请检查会话请求字段。", issues)


@app.exception_handler(ServiceError)
async def service_error(_: Request, error: ServiceError) -> JSONResponse:
    return error_response(error.status, error.code, str(error), [])


@app.post("/v1/agent/chat", summary="完成首轮查证并返回逐项引用")
def chat(request: ChatRequest) -> dict:
    if request.enable_followup:
        raise ServiceError(501, "followup_not_enabled", "当前版本支持首轮查证，补查流程待接入。")
    with httpx.Client(trust_env=False) as client:
        upstreams = Upstreams(
            client,
            os.getenv("ATC_KB_URL", "http://127.0.0.1:8765").rstrip("/"),
            os.getenv("ATC_MODELS_URL", "http://127.0.0.1:8766").rstrip("/"),
        )
        result = workflow.invoke({"request": request, "upstreams": upstreams})
    return result["session"]
