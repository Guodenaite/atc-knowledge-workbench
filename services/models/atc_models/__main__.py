"""Command line: serve the gateway, show the menu, or ask one model from the terminal."""

import argparse
from pathlib import Path
from socketserver import ThreadingMixIn
import sys
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from .config import load_config
from .contracts import ChatRequest, GatewayError, Message
from .http import create_app
from .service import Gateway


DEFAULT_PORT = 8766  # The knowledge base (2) uses 8765.


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class QuietHandler(WSGIRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - signature from the standard library
        pass


def main() -> None:
    parser = argparse.ArgumentParser(prog="atc-models", description="空管知识工作台 · 统一模型网关")
    parser.add_argument("--config", type=Path, default=Path("models.toml"), help="模型配置文件，默认 ./models.toml")
    parser.add_argument("--log", type=Path, default=None, help="调用日志路径，默认 ~/.atc-workbench/logs/model-calls.jsonl")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="在本机启动网关")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    commands.add_parser("models", help="列出模型及当前状态")
    ask = commands.add_parser("chat", help="在终端向一个模型提问")
    ask.add_argument("--model", required=True, help="模型 id，例如 mock、deepseek-chat")
    ask.add_argument("question")
    args = parser.parse_args()

    try:
        gateway = Gateway(load_config(args.config), log_path=args.log)
        if args.command == "models":
            print(gateway.list_models().model_dump_json(indent=2))
        elif args.command == "chat":
            request = ChatRequest(model=args.model, messages=(Message(role="user", content=args.question),))
            print(gateway.chat(request).model_dump_json(indent=2))
        else:
            with make_server(
                "127.0.0.1", args.port, create_app(gateway), server_class=LocalServer, handler_class=QuietHandler,
            ) as server:
                print(f"http://127.0.0.1:{server.server_port}", flush=True)
                print(f"调用日志：{gateway.log_path}", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
    except GatewayError as error:
        print(error.response.model_dump_json(indent=2), file=sys.stderr)
        sys.exit(1)
    except OSError as error:
        print(GatewayError("operation_failed", str(error)).response.model_dump_json(indent=2), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
