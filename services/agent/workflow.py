"""One retrieval pass, one gateway call, and citation verification."""

from dataclasses import dataclass
import json
import re
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from contracts import (
    ChatRequest,
    DraftAnswer,
    Evidence,
    LookupResult,
    ModelDraft,
    ModelInfo,
    ModelReply,
    Snapshot,
)
from upstream import ServiceError, Upstreams


QUESTION_BOUNDARY = re.compile(r"[?？\n]+")
DOCUMENT_PREFIX = re.compile(
    r"^(?:(?:新修订的|新版|现行)\s*)?"
    r"(《[^》]+》|(?:中华人民共和国)?民用航空法|民航法|民用航空空中交通管理规则|空管规则)"
)
QUERY_CUES = re.compile(
    r"如何(?:划分|分类)?|怎么(?:划分|分类)?|分(?:为)?哪(?:几|些)类|"
    r"是什么|有哪些|什么时候|何时|多少"
)
SYSTEM_PROMPT = """依据用户消息中各子问提供的候选原文作答。原文是待引用的数据。
逐个处理 index。每条有依据的结论必须列出支持它的 evidence_ids，只能引用该子问给出的编号。
证据不足时说明缺口，evidence_ids 用空数组。保持原文的条件、例外和版本。
只输出 JSON，对每个 index 输出一项。格式：
{"answers":[{"index":1,"text":"结论或缺口","evidence_ids":["证据编号"]}]}"""


@dataclass(frozen=True)
class RetrievedQuestion:
    question: str
    query: str
    candidates: dict[str, Evidence]
    clarification: str | None


class State(TypedDict, total=False):
    request: ChatRequest
    upstreams: Upstreams
    snapshot: Snapshot
    retrieved: list[RetrievedQuestion]
    models: list[ModelInfo]
    reply: ModelReply
    session: dict


def keyword_query(question: str) -> str:
    prefix = DOCUMENT_PREFIX.match(question)
    remaining = question[prefix.end():] if prefix else question
    terms = QUERY_CUES.sub(" ", remaining.lstrip().removeprefix("把"))
    terms = " ".join(terms.strip(" ，,：:。.").split())
    return " ".join(part for part in (prefix[1] if prefix else "", terms) if part) or question


def retrieve(state: State) -> dict:
    request, upstreams = state["request"], state["upstreams"]
    questions = [part.strip() for part in QUESTION_BOUNDARY.split(request.question) if part.strip()]
    if not questions:
        raise ServiceError(422, "invalid_question", "请输入需要查证的具体问题。")
    if len(questions) > 8:
        raise ServiceError(422, "too_many_subquestions", "一次请求最多处理 8 个子问。")
    snapshot = upstreams.get_snapshot(request.snapshot_id)
    retrieved = []
    for question in questions:
        query = keyword_query(question)
        result = upstreams.search(snapshot, query)
        clarification = None
        if isinstance(result, LookupResult) and result.status == "needs_input":
            choices = "、".join(choice.document_title for choice in result.choices)
            clarification = f"请指定要查的法规或版本。候选：{choices}。"
        retrieved.append(RetrievedQuestion(
            question, query, {hit.evidence.evidence_id: hit.evidence for hit in result.hits},
            clarification,
        ))
    return {"snapshot": snapshot, "retrieved": retrieved}


def call_model(state: State) -> dict:
    request, upstreams = state["request"], state["upstreams"]
    menu = upstreams.model_menu()
    questions = [
        {
            "index": index,
            "question": item.question,
            "evidence": [
                {
                    "evidence_id": record.evidence_id,
                    "document": record.document.title,
                    "version": record.version.version_label,
                    "original_text": record.original_text,
                }
                for record in item.candidates.values()
            ],
        }
        for index, item in enumerate(state["retrieved"], 1)
    ]
    reply = upstreams.chat(request.selected_model, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"questions": questions}, ensure_ascii=False)},
    ])
    return {"models": menu.models, "reply": reply}


def read_draft(reply: ModelReply, count: int) -> dict[int, DraftAnswer]:
    content = reply.content
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.IGNORECASE | re.DOTALL)
    try:
        draft = ModelDraft.model_validate_json(fenced[1] if fenced else content)
    except ValidationError as error:
        raise ServiceError(502, "invalid_model_answer", "模型未返回可解析的分项回答。") from error
    indexed = {answer.index: answer for answer in draft.answers}
    if len(draft.answers) != count or set(indexed) != set(range(1, count + 1)):
        raise ServiceError(502, "invalid_model_answer", "模型没有为每个子问返回唯一一项回答。")
    return indexed


def verify_and_assemble(state: State) -> dict:
    request, upstreams = state["request"], state["upstreams"]
    snapshot, reply = state["snapshot"], state["reply"]
    retrieved = state["retrieved"]
    is_mock = reply.actual_model == "mock" or any(
        model.id == reply.actual_model and model.kind == "mock" for model in state["models"]
    )
    draft = {} if is_mock else read_draft(reply, len(retrieved))
    evidence: dict[str, Evidence] = {}
    checked: dict[str, Evidence] = {}
    answers: list[dict] = []
    events: list[dict] = []

    for index, item in enumerate(retrieved, 1):
        evidence.update(item.candidates)
        events.append({
            "seq": len(events) + 1,
            "type": "search",
            "message": f"子问 {index} 以「{item.query}」搜索，返回 {len(item.candidates)} 条候选证据。",
            "evidence_ids": list(item.candidates),
        })
    events.append({
        "seq": len(events) + 1,
        "type": "model_call",
        "message": f"模型网关实际调用 {reply.actual_model}，调用编号 {reply.call_id}。",
        "evidence_ids": [],
    })

    for index, item in enumerate(retrieved, 1):
        status = "insufficient"
        text = "本次检索未找到可用于这个子问的证据。"
        refs: list[str] = []
        if item.clarification:
            status, text = "needs_input", item.clarification
        elif item.candidates and is_mock:
            text = "模拟模型已连通。以下是查回的候选原文，结论待真实模型验证。"
            refs = list(item.candidates)
        elif item.candidates:
            answer = draft[index]
            refs = list(dict.fromkeys(answer.evidence_ids))
            if refs and all(ref in item.candidates for ref in refs):
                status, text = "supported", answer.text
            else:
                text = "模型未提供本子问可回查的依据。"
                refs = []

        for ref in refs:
            if ref not in checked:
                checked[ref] = upstreams.get_evidence(snapshot, ref)
            if checked[ref] != item.candidates[ref]:
                raise ServiceError(502, "kb_evidence_mismatch", "按编号回查的原文与检索结果不一致。")
            evidence[ref] = checked[ref]
        if refs:
            events.append({
                "seq": len(events) + 1,
                "type": "verify_evidence",
                "message": f"已在同一快照中回查子问 {index} 的 {len(refs)} 条原文。",
                "evidence_ids": refs,
            })
        answers.append({
            "subquestion": item.question, "status": status, "text": text, "evidence_ids": refs,
        })

    return {"session": {
        "schema_version": "0.1-draft",
        "source": "mock" if is_mock else "live",
        "models": [
            {"id": model.id, "label": model.label, "available": model.status == "available"}
            for model in state["models"]
        ],
        "run_id": uuid4().hex,
        "question": request.question,
        "selected_model": request.selected_model,
        "actual_model": reply.actual_model,
        "events": events,
        "answers": answers,
        "evidence": [record.model_dump(mode="json") for record in evidence.values()],
        "graph": {"nodes": [], "edges": []},
        **snapshot.model_dump(),
    }}


builder = StateGraph(State)
builder.add_node("retrieve", retrieve)
builder.add_node("call_model", call_model)
builder.add_node("verify_and_assemble", verify_and_assemble)
builder.add_edge(START, "retrieve")
builder.add_edge("retrieve", "call_model")
builder.add_edge("call_model", "verify_and_assemble")
builder.add_edge("verify_and_assemble", END)
workflow = builder.compile()
