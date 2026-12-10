"""Provider-native web search for the desktop's cloud answer modes."""

from dataclasses import dataclass
import json
from urllib.parse import urljoin, urlsplit
from urllib.request import Request

from .config import ModelSpec
from .contracts import ChatRequest, GatewayError, Usage, WebSource
from .providers import THINK_BLOCK, UpstreamResult, headers_for, upstream_response


@dataclass(frozen=True)
class WebResult(UpstreamResult):
    searched: bool
    sources: tuple[WebSource, ...]


def add_source(sources: dict[str, WebSource], item: dict) -> None:
    url = item.get("url")
    if not isinstance(url, str) or len(url) > 4096 or any(char.isspace() for char in url):
        return
    try:
        target = urlsplit(url)
        if target.scheme not in {"https", "http"} or not target.hostname or target.username is not None:
            return
    except ValueError:
        return
    title = item.get("title")
    sources.setdefault(url, WebSource(title=(title or target.hostname)[:300] if isinstance(title, str)
                                     else target.hostname, url=url))


def make_post(url: str, key: str | None, body: dict, *, sse: bool = False) -> Request:
    headers = headers_for(key)
    if sse:
        headers.update({"Accept": "text/event-stream", "X-DashScope-SSE": "enable"})
    return Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                   headers=headers, method="POST")


def qwen_events(response):
    if response.headers.get_content_type() != "text/event-stream":
        yield json.load(response)
        return
    for line in response:
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            break
        if payload:
            yield json.loads(payload)


def text_parts(content: str | list | None) -> str:
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict)
                       and isinstance(part.get("text"), str))
    return content if isinstance(content, str) else ""


def first_message(output: dict) -> dict:
    choices = output.get("choices") or []
    return (choices[0].get("message") or {}) if choices else {}


def qwen_search(spec: ModelSpec, key: str | None, request: ChatRequest) -> WebResult:
    url = urljoin(spec.base_url, "/api/v1/services/aigc/text-generation/generation")
    post = make_post(url, key, {
        "model": spec.model,
        "input": {"messages": [message.model_dump() for message in request.messages]},
        "parameters": {
            "result_format": "message", "incremental_output": True, "enable_search": True,
            "max_tokens": 2500,
            "search_options": {"search_strategy": "agent", "forced_search": True, "enable_source": True,
                               "enable_citation": True},
        },
    }, sse=True)
    chunks = []
    sources: dict[str, WebSource] = {}
    usage = {}
    with upstream_response(spec, post) as response:
        for event in qwen_events(response):
            if event.get("code"):
                raise GatewayError("upstream_error", f"{spec.label} 联网请求失败（{event['code']}）。")
            output = event.get("output") or {}
            chunks.append(text_parts(first_message(output).get("content")))
            for item in (output.get("search_info") or {}).get("search_results") or []:
                add_source(sources, item)
            usage = event.get("usage") or usage
    return WebResult("".join(chunks), spec.model, Usage(prompt_tokens=usage.get("input_tokens"),
                     completion_tokens=usage.get("output_tokens")), bool(sources), tuple(sources.values()))


def deepseek_search(spec: ModelSpec, key: str | None, request: ChatRequest) -> WebResult:
    url = spec.base_url.rstrip("/") + "/chat/completions"
    post = make_post(url, key, {
        "model": spec.model, "messages": [message.model_dump() for message in request.messages], "stream": False,
        "thinking": {"type": "disabled"}, "tools": [{"type": "deepseek_web_search"}], "max_tokens": 2500,
    })
    with upstream_response(spec, post) as response:
        data = json.load(response)
    message = first_message(data)
    sources: dict[str, WebSource] = {}
    for annotation in message.get("annotations") or []:
        if annotation.get("type") == "url_citation":
            add_source(sources, annotation.get("url_citation") or {})
    searched = bool(sources)
    for step in message.get("server_tool_calls") or []:
        for call in step.get("calls") or []:
            if call.get("type") != "deepseek_web_search" or call.get("status") != "completed":
                continue
            searched = True
            for item in call.get("sources") or []:
                add_source(sources, item)
    usage = data.get("usage") or {}
    return WebResult(text_parts(message.get("content")), data.get("model") or spec.model,
                     Usage(prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens")),
                     searched, tuple(sources.values()))


def web_chat(spec: ModelSpec, key: str | None, request: ChatRequest) -> WebResult:
    provider = qwen_search if spec.web_search == "dashscope" else deepseek_search
    result = provider(spec, key, request)
    if not THINK_BLOCK.sub("", result.content).strip():
        raise GatewayError("bad_response", f"{spec.label} 没有返回可显示的联网回答。")
    return result
