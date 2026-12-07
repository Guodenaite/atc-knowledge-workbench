"""Command line handoff for validation, catalog import, and local serving."""

import argparse
import json
from pathlib import Path
import sqlite3
from socketserver import ThreadingMixIn
import sys
from wsgiref.simple_server import WSGIServer, make_server

from . import KBError, KnowledgeBase, SQLiteCatalog, validate_source
from .http import create_app
from .openapi import openapi_document, source_bundle_schema
from .store import manifest


class LocalServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def format_json(value: dict) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(prog="atc-kb", description="空管知识库模块")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="校验资料包并输出摘要")
    check.add_argument("source", type=Path)
    importer = commands.add_parser("import", help="事务导入一个快照")
    importer.add_argument("source", type=Path)
    importer.add_argument("--db", type=Path, required=True)
    serve = commands.add_parser("serve", help="启动本机查询接口")
    serve.add_argument("--db", type=Path, required=True)
    serve.add_argument("--port", type=int, default=8765)
    schemas = commands.add_parser("export-schemas", help="导出 OpenAPI 和资料包 Schema")
    schemas.add_argument("destination", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "validate":
            print(manifest(validate_source(args.source.read_bytes())).model_dump_json(indent=2))
        elif args.command == "import":
            print(SQLiteCatalog(args.db).import_source(args.source.read_bytes()).model_dump_json(indent=2))
        elif args.command == "export-schemas":
            args.destination.mkdir(parents=True, exist_ok=True)
            (args.destination / "openapi.json").write_text(
                format_json(openapi_document()), encoding="utf-8", newline="\n",
            )
            (args.destination / "source-bundle.schema.json").write_text(
                format_json(source_bundle_schema()), encoding="utf-8", newline="\n",
            )
        else:
            catalog = SQLiteCatalog(args.db)
            catalog.check()
            with make_server(
                "127.0.0.1", args.port, create_app(KnowledgeBase(catalog)), server_class=LocalServer,
            ) as server:
                print(f"http://127.0.0.1:{server.server_port}", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
    except (KBError, OSError, sqlite3.Error) as error:
        if isinstance(error, KBError):
            problem = error
        else:
            problem = KBError("operation_failed", str(error))
        print(problem.response.model_dump_json(indent=2), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
