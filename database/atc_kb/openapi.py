"""Generate published schemas from the runtime contract models."""

from typing import Literal

from pydantic import BaseModel, TypeAdapter
from pydantic.json_schema import models_json_schema

from .contracts import (
    Direction, ErrorResponse, EvidenceBatchRequest, EvidenceBatchResponse, EvidenceResponse, Identifier,
    LookupRequest, LookupResponse, RelationsResponse, SearchRequest, SearchResponse, Sha256, Snapshot,
    SourceBundle, Text, VersionsResponse,
)


API_VERSION = "1.2.0"
SNAPSHOT_PATH = "/v1/snapshots/{snapshot_id}"
DIGEST_HEADER = "X-KB-Snapshot-SHA256"
MAX_JSON_BYTES = 65_536


def source_bundle_schema() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **SourceBundle.model_json_schema(),
    }


def openapi_document() -> dict:
    outputs = (
        Snapshot, SearchResponse, LookupResponse, VersionsResponse, EvidenceResponse,
        EvidenceBatchResponse, RelationsResponse, ErrorResponse,
    )
    model_modes: list[tuple[type[BaseModel], Literal["validation", "serialization"]]] = [
        (model, "serialization") for model in outputs
    ]
    model_modes.extend((model, "validation") for model in (SearchRequest, LookupRequest, EvidenceBatchRequest))
    refs, definitions = models_json_schema(model_modes, ref_template="#/components/schemas/{model}")

    def parameter(name: str, place: str, schema: dict, *, required: bool = True, description: str = "") -> dict:
        return {"name": name, "in": place, "required": required, "schema": schema, "description": description}

    def responses(output: type[BaseModel], *, search: bool = False) -> dict:
        descriptions = {
            "400": "请求格式或参数无效",
            "404": "快照、文件、条款或证据不存在",
            "409": "快照摘要不匹配或文档名称有歧义",
            "503": "知识库目录不可用",
        }
        if search:
            descriptions.update({"413": "请求体超过 65536 字节", "415": "请求体需要 application/json"})
        error_ref = refs[(ErrorResponse, "serialization")]
        return {
            "200": {
                "description": "查询成功",
                "content": {"application/json": {"schema": refs[(output, "serialization")]}},
            },
            **{
                status: {"description": message, "content": {"application/json": {"schema": error_ref}}}
                for status, message in descriptions.items()
            },
        }

    batch_responses = responses(EvidenceBatchResponse, search=True)
    batch_responses["404"]["description"] = "快照不存在"
    batch_responses["409"]["description"] = "快照摘要不匹配"

    identifier = TypeAdapter(Identifier).json_schema()
    common = [
        parameter("snapshot_id", "path", identifier, description="指定整库快照"),
        parameter(
            DIGEST_HEADER, "header", TypeAdapter(Sha256).json_schema(), required=False,
            description="传入预期 SHA-256 后，内容摘要不同会返回 snapshot_mismatch",
        ),
    ]
    return {
        "openapi": "3.1.0",
        "info": {"title": "空管知识库查询接口", "version": API_VERSION},
        "paths": {
            SNAPSHOT_PATH: {
                "parameters": common,
                "get": {
                    "operationId": "getSnapshot", "summary": "查快照摘要和记录数量",
                    "responses": responses(Snapshot),
                },
            },
            SNAPSHOT_PATH + "/search": {
                "parameters": common,
                "post": {
                    "operationId": "searchEvidence", "summary": "检索候选证据",
                    "description": "text 模式要求 query。structured 模式接受 query、筛选或两者并用。",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": refs[(SearchRequest, "validation")]}},
                    },
                    "responses": responses(SearchResponse, search=True),
                },
            },
            SNAPSHOT_PATH + "/lookup": {
                "parameters": common,
                "post": {
                    "operationId": "lookupEvidence", "summary": "按法规名、条号或关键词查证",
                    "description": (
                        "解析法规名和条号，或用法规名限定关键词检索。"
                        "条号对应多个文件或版本时返回 needs_input 和可选编号。"
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": refs[(LookupRequest, "validation")]}},
                    },
                    "responses": responses(LookupResponse, search=True),
                },
            },
            SNAPSHOT_PATH + "/versions": {
                "parameters": common,
                "get": {
                    "operationId": "listVersions", "summary": "按文件查可用版本",
                    "parameters": [parameter(
                        "document", "query", TypeAdapter(Text).json_schema(), description="文件编号、全称或别名",
                    )],
                    "responses": responses(VersionsResponse),
                },
            },
            SNAPSHOT_PATH + "/evidence/{evidence_id}": {
                "parameters": [*common, parameter("evidence_id", "path", identifier)],
                "get": {
                    "operationId": "getEvidence", "summary": "按证据编号回查原文",
                    "responses": responses(EvidenceResponse),
                },
            },
            SNAPSHOT_PATH + "/evidence-batch": {
                "parameters": common,
                "post": {
                    "operationId": "batchGetEvidence", "summary": "一次回查多条原文",
                    "description": (
                        "一次传入 1 至 100 个证据编号。按首次出现顺序去重并返回已找到的证据，"
                        "缺失编号列在 data.missing_ids。"
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": refs[(EvidenceBatchRequest, "validation")]}},
                    },
                    "responses": batch_responses,
                },
            },
            SNAPSHOT_PATH + "/clauses/{clause_id}/relations": {
                "parameters": [*common, parameter("clause_id", "path", identifier)],
                "get": {
                    "operationId": "listRelations", "summary": "查条款的一跳关系与出处",
                    "parameters": [parameter(
                        "direction", "query", {**TypeAdapter(Direction).json_schema(), "default": "both"},
                        required=False, description="相对指定条款的方向",
                    )],
                    "responses": responses(RelationsResponse),
                },
            },
        },
        "components": {"schemas": definitions["$defs"]},
    }
