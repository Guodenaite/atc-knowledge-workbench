import io
import json
from email.message import Message
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from wsgiref.util import setup_testing_defaults

from atc_models.config import load_config
from atc_models.http import create_app
from atc_models.service import Gateway


CONFIG = Path(__file__).resolve().parents[1] / "models.toml"


class FixtureResponse(io.BytesIO):
    def __init__(self, payload: bytes, mime: str) -> None:
        super().__init__(payload)
        self.headers = Message()
        self.headers["Content-Type"] = mime


class WebChatTests(unittest.TestCase):
    def setUp(self) -> None:
        log = tempfile.TemporaryDirectory()
        self.addCleanup(log.cleanup)
        self.app = create_app(Gateway(load_config(CONFIG), log_path=Path(log.name) / "calls.jsonl",
                                      env={"DASHSCOPE_API_KEY": "fixture", "DEEPSEEK_API_KEY": "fixture"}))

    def post(self, model: str, *, path: str = "/v1/web-chat", origin: str | None = None):
        env = {}
        setup_testing_defaults(env)
        payload = {"model": model, "question": "光合作用是什么？"} if path == "/v1/web-chat" else {
            "model": model, "messages": [{"role": "user", "content": "测试"}],
        }
        body = json.dumps(payload).encode()
        env.update(REQUEST_METHOD="POST", PATH_INFO=path, CONTENT_TYPE="application/json",
                   CONTENT_LENGTH=str(len(body)), **{"wsgi.input": io.BytesIO(body)})
        if origin:
            env["HTTP_ORIGIN"] = origin
        status = []
        result = self.app(env, lambda s, _: status.append(s))
        return status[0], json.loads(b"".join(result))

    @patch("atc_models.providers.open_url")
    def test_qwen_search_collects_streamed_text_and_provider_sources(self, open_url) -> None:
        source = {"title": "网页", "url": "https://example.org/source"}
        frames = [
            {"output": {"choices": [{"message": {"content": "第一段"}}],
                        "search_info": {"search_results": [source, {"url": "javascript:alert(1)"}]}}},
            {"output": {"choices": [{"message": {"content": "第二段"}}],
                        "search_info": {"search_results": [source]}}, "usage": {"input_tokens": 10}},
        ]
        payload = "".join(f"data: {json.dumps(frame)}\n\n" for frame in frames)
        open_url.return_value = FixtureResponse(payload.encode(), "text/event-stream")

        status, response = self.post("qwen-plus")

        self.assertEqual(status, "200 OK")
        request = open_url.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/aigc/text-generation/generation"))
        parameters = json.loads(request.data)["parameters"]
        self.assertTrue(parameters["enable_search"])
        self.assertTrue(parameters["search_options"]["forced_search"])
        self.assertEqual(response["content"], "第一段第二段")
        self.assertTrue(response["searched"])
        self.assertEqual(response["sources"], [source])

    @patch("atc_models.providers.open_url")
    def test_deepseek_uses_flash_web_tool_and_provider_citations(self, open_url) -> None:
        source = {"title": "网页", "url": "https://example.org/source"}
        message = {
            "content": "带来源的回答",
            "annotations": [{"type": "url_citation", "url_citation": source}],
            "server_tool_calls": [{"calls": [{"type": "deepseek_web_search", "status": "completed",
                                              "sources": [source]}]}],
        }
        data = {"model": "deepseek-flash", "choices": [{"message": message}]}
        open_url.return_value = FixtureResponse(json.dumps(data).encode(), "application/json")

        status, response = self.post("deepseek-chat")

        self.assertEqual(status, "200 OK")
        payload = json.loads(open_url.call_args.args[0].data)
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["tools"], [{"type": "deepseek_web_search"}])
        self.assertEqual(response["upstream_model"], "deepseek-flash")
        self.assertTrue(response["searched"])
        self.assertEqual(response["sources"], [source])

    def test_web_route_rejects_mock_and_foreign_origins(self) -> None:
        self.assertTrue(self.post("mock")[0].startswith("400"))
        self.assertTrue(self.post("deepseek-chat", origin="https://example.org")[0].startswith("403"))
        status, response = self.post("mock", path="/v1/chat")
        self.assertEqual(status, "200 OK")
        self.assertNotIn("searched", response)
