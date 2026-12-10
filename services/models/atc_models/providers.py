"""Talks to the actual model services.

Qwen (DashScope), DeepSeek, vLLM and Ollama all expose the OpenAI-compatible
/chat/completions API, so one client covers every real model. The mock model
answers locally so the agent and desktop can work before any real model is up.
"""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import re
import socket
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from .config import ModelSpec
from .contracts import ChatRequest, GatewayError, ModelStatus, Usage


THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", re.DOTALL)
PROBE_TIMEOUT_SECONDS = 2.0


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
DIRECT = build_opener(ProxyHandler({}))


def open_url(request: Request, timeout: float):
    """Loopback services (SSH tunnel, Ollama) never go through a system proxy such as a VPN client;
    a proxy would turn "nothing is listening" into a misleading HTTP error. Remote APIs keep the system setting."""
    if urlsplit(request.full_url).hostname in LOOPBACK_HOSTS:
        return DIRECT.open(request, timeout=timeout)
    return urlopen(request, timeout=timeout)


@dataclass(frozen=True)
class UpstreamResult:
    content: str
    upstream_model: str | None
    usage: Usage | None


def mock_chat(request: ChatRequest) -> UpstreamResult:
    last_user = next((m.content for m in reversed(request.messages) if m.role == "user"), "")
    content = (
        "【模拟回答】这是 mock 模型的固定格式回复，不代表任何真实模型。"
        f"本次收到 {len(request.messages)} 条消息，最后一条用户消息是：{last_user[:200]}"
    )
    return UpstreamResult(content=content, upstream_model="mock", usage=None)


def headers_for(api_key: str | None) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def upstream_message(error: HTTPError) -> str:
    try:
        data = json.loads(error.read(2000).decode("utf-8", "replace"))
        detail = data.get("error", data)
        if isinstance(detail, dict):
            detail = detail.get("message") or detail
        return str(detail)[:300]
    except (ValueError, OSError, AttributeError):
        return error.reason if isinstance(error.reason, str) else ""


def is_timeout(error: BaseException) -> bool:
    reason = getattr(error, "reason", error)
    return isinstance(reason, (TimeoutError, socket.timeout))


@contextmanager
def upstream_response(spec: ModelSpec, request: Request):
    try:
        with open_url(request, spec.timeout_seconds) as response:
            yield response
    except HTTPError as error:
        detail = upstream_message(error)
        token = (request.get_header("Authorization") or "").removeprefix("Bearer ")
        if token:
            detail = detail.replace(token, "[已隐藏]")
        if error.code in (401, 403):
            raise GatewayError("auth_failed", f"{spec.label} 拒绝了密钥（HTTP {error.code}）：{detail}") from None
        if error.code == 429:
            raise GatewayError("rate_limited", f"{spec.label} 调用过于频繁或额度不足：{detail}") from None
        raise GatewayError("upstream_error", f"{spec.label} 返回 HTTP {error.code}：{detail}") from None
    except (URLError, OSError) as error:
        if is_timeout(error):
            raise GatewayError("upstream_timeout", f"{spec.label} 超过 {spec.timeout_seconds:g} 秒未响应") from None
        raise GatewayError("unavailable", f"无法连接 {spec.label} 服务") from None
    except ValueError:
        raise GatewayError("bad_response", f"{spec.label} 返回的不是有效 JSON") from None


def openai_chat(spec: ModelSpec, api_key: str | None, request: ChatRequest) -> UpstreamResult:
    body: dict[str, Any] = {
        **spec.extra_body,
        "model": spec.model,
        "messages": [m.model_dump() for m in request.messages],
        "stream": False,
    }
    if request.temperature is not None:
        body["temperature"] = request.temperature
    if request.max_tokens is not None:
        body["max_tokens"] = request.max_tokens

    upstream = Request(
        spec.base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers_for(api_key),
        method="POST",
    )
    with upstream_response(spec, upstream) as response:
        data = json.load(response)

    try:
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise TypeError
    except (KeyError, IndexError, TypeError):
        raise GatewayError("bad_response", f"{spec.label} 的返回缺少回答内容") from None

    raw_usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
    usage = None
    if raw_usage:
        usage = Usage(
            prompt_tokens=raw_usage.get("prompt_tokens"),
            completion_tokens=raw_usage.get("completion_tokens"),
        )
    returned = data.get("model") if isinstance(data.get("model"), str) else None
    return UpstreamResult(content=THINK_BLOCK.sub("", content).strip(), upstream_model=returned, usage=usage)


def openai_probe(spec: ModelSpec, api_key: str | None) -> ModelStatus:
    """Asks a self-hosted service (vLLM / Ollama) whether it currently serves this model."""
    probe = Request(spec.base_url.rstrip("/") + "/models", headers=headers_for(api_key), method="GET")
    try:
        with open_url(probe, min(PROBE_TIMEOUT_SECONDS, spec.timeout_seconds)) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        return "missing_key" if error.code in (401, 403) else "unreachable"
    except (URLError, OSError, ValueError):
        return "unreachable"
    served = {item.get("id") for item in data.get("data", []) if isinstance(item, dict)}
    return "available" if spec.model in served else "unreachable"
