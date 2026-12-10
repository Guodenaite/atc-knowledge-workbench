"""Local HTTP entry point for the desktop session."""

import os
from time import perf_counter

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from contracts import ChatRequest, ClarifyRequest
from public_search import PublicSearchRequest, PublicSearchResult, search_public_sources
from upstream import MODEL_TEMPERATURE, SEARCH_TOP_K, ServiceError, Upstreams
from workflow import workflow

app = FastAPI(title="空管知识工作台 · 会话接口", version="0.4.0")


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


@app.post("/v1/agent/chat", summary="查证空管问题并按需补查一次")
def chat(request: ChatRequest) -> dict:
    return run_chat(request)


@app.post("/v1/agent/clarify", summary="用用户选定的法规继续查证一个子问")
def clarify(request: ClarifyRequest) -> dict:
    return run_chat(request)


@app.post("/v1/agent/public-search", summary="查交通运输部公开规章及原文")
def public_search(request: PublicSearchRequest) -> PublicSearchResult:
    return search_public_sources(request)


def run_chat(request: ChatRequest) -> dict:
    started = perf_counter()
    with httpx.Client(trust_env=False) as client:
        upstreams = Upstreams(
            client,
            os.getenv("ATC_KB_URL", "http://127.0.0.1:8765").rstrip("/"),
            os.getenv("ATC_MODELS_URL", "http://127.0.0.1:8766").rstrip("/"),
        )
        auto_web = os.getenv("ATC_AUTO_WEB_SEARCH", "1") == "1"
        result = workflow.invoke({"request": request, "upstreams": upstreams, "auto_web": auto_web})
    counts = upstreams.request_counts
    return {
        **result["session"],
        "metrics": {
            "elapsed_ms": round((perf_counter() - started) * 1000),
            "kb_requests": counts["kb_requests"],
            "lookup_requests": counts["lookup_requests"],
            "search_requests": counts["search_requests"],
            "gateway_requests": counts["gateway_requests"],
            "model_calls": counts["model_calls"],
            "retrieval_top_k": SEARCH_TOP_K,
            "model_temperature": MODEL_TEMPERATURE,
        },
    }
