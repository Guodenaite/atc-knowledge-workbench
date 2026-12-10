"""Run a pinned first pass and optionally one targeted follow-up."""

from dataclasses import dataclass, replace
import json
import re
from typing import Literal, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from contracts import (
    ChatRequest, DraftAnswer, Evidence, LookupResult, ModelDraft, ModelInfo, ModelReply, Relation, Snapshot,
)
from upstream import ServiceError, Upstreams


QUESTION_BOUNDARY = re.compile(r"[?？\n]+")
DOCUMENT_PREFIX = re.compile(
    r"^(?:(?:新修订的|新版|现行)\s*)?"
    r"(《[^》]+》|(?:中华人民共和国)?民用航空法|民航法|民用航空空中交通管理规则|空管规则)"
)
ARTICLE_PREFIX = re.compile(r"第\s*[0-9０-９零〇一二两三四五六七八九十百千]+\s*条(?:之[一二三四五六七八九十0-9]+)?")
QUERY_CUES = re.compile(
    r"如何(?:划分|分类)?|怎么(?:划分|分类)?|分(?:为)?哪(?:几|些)类|"
    r"是什么|有哪些|什么时候|何时|多少"
)
RELATED_CUES = re.compile(r"关联(?:的)?(?:条款|条文|规定)|相关条款|引用(?:的)?条款")
VERSION_CUES = re.compile(r"版本|修订|施行|生效|发布")
REQUESTED_YEAR = re.compile(r"(?:19|20)\d{2}(?=年)")
CONTEXT_RULES = (
    (re.compile(r"^(?:请问\s*)?(?:这|该)(?:个|座)机场(?:是|属于)"), "请提供机场名称或机场代码。"),
    (re.compile(r"^(?:今天|现在)?(?:这|该)架(?:飞机|航空器|无人机)"), "请补充航空器型号和当前运行场景。"),
    (re.compile(r"^(?:今天|现在|当前).*(?:能见度|风速|横风|顺风)"), "请补充机场、时间和对应的现场气象数据。"),
    (re.compile(r"^我(?:该|要|能).*(?:高度层|在哪飞)"), "请补充航空器、空域及飞行阶段。"),
)
SYSTEM_PROMPT = """只输出 JSON 对象，顶层键为 answers。每项包含 index、text 和 evidence_ids。
answers 的数量和 index 必须与输入 questions 一一对应。只根据该子问 evidence 的原文回答。
text 写具体答案并保留条款的条件、例外和版本。evidence_ids 只能使用该子问提供的编号。
证据不足时说明缺口，evidence_ids 用空数组。缺少用户条件时可额外用 needs_input 给出追问。
需要补查法规时可额外提供 followup_query，填入短检索词。"""


@dataclass(frozen=True)
class RetrievedQuestion:
    question: str
    query: str
    candidates: dict[str, Evidence]
    clarification: str | None = None


@dataclass(frozen=True)
class FollowUp:
    index: int
    action: Literal["relation", "version", "search"]
    target: str


class State(TypedDict, total=False):
    request: ChatRequest
    upstreams: Upstreams
    snapshot: Snapshot
    retrieved: list[RetrievedQuestion]
    models: list[ModelInfo]
    actual_model: str
    is_mock: bool
    drafts: dict[int, DraftAnswer]
    events: list[dict]
    followup: FollowUp | None
    relations: list[Relation]
    session: dict


def event(events: list[dict], kind: str, message: str, evidence_ids: list[str]) -> None:
    events.append({
        "seq": len(events) + 1, "type": kind, "message": message, "evidence_ids": evidence_ids,
    })


def keyword_query(question: str) -> str:
    prefix = DOCUMENT_PREFIX.match(question)
    remaining = (question[prefix.end():] if prefix else question).lstrip(" ：:，,")
    article = ARTICLE_PREFIX.match(remaining)
    terms = article[0] if article else QUERY_CUES.sub(" ", remaining.removeprefix("把"))
    terms = " ".join(terms.strip(" ，,：:。.").split())
    return " ".join(part for part in (prefix[1] if prefix else "", terms) if part) or question


def lookup_question(upstreams: Upstreams, snapshot: Snapshot, question: str, query: str,
                    *, version_id: str | None = None) -> RetrievedQuestion:
    result = upstreams.search(snapshot, query, version_id=version_id)
    candidates = {hit.evidence.evidence_id: hit.evidence for hit in result.hits}
    clarification = None
    if isinstance(result, LookupResult) and result.status == "needs_input":
        choices = "、".join(choice.version_label or choice.document_title for choice in result.choices)
        clarification = f"请指定要查的法规或版本。候选：{choices}。"
    elif not candidates:
        clarification = next((prompt for pattern, prompt in CONTEXT_RULES if pattern.search(question)), None)
    return RetrievedQuestion(question, query, candidates, clarification)


def verified_round(upstreams: Upstreams, snapshot: Snapshot, candidates: dict[str, Evidence],
                   additional: list[str], events: list[dict]) -> dict[str, Evidence]:
    requested = list(dict.fromkeys([*candidates, *additional]))
    if not requested:
        return {}
    batch = upstreams.get_evidence_batch(snapshot, requested)
    verified = {item.evidence_id: item for item in batch.items}
    if any(verified.get(key) != original for key, original in candidates.items()):
        raise ServiceError(502, "kb_evidence_mismatch", "已命中的证据与同一快照回查的原文不一致。")
    message = f"已在同一快照回查 {len(verified)} 条原文。"
    if batch.missing_ids:
        message += f"另有 {len(batch.missing_ids)} 个请求编号未找到。"
    event(events, "verify_evidence", message, list(verified))
    return verified


def retrieve(state: State) -> dict:
    request, upstreams = state["request"], state["upstreams"]
    questions = [part.strip() for part in QUESTION_BOUNDARY.split(request.question) if part.strip()]
    if not questions:
        raise ServiceError(422, "invalid_question", "请输入需要查证的具体问题。")
    if len(questions) > 8:
        raise ServiceError(422, "too_many_subquestions", "一次请求最多处理 8 个子问。")
    snapshot = upstreams.get_snapshot(request.snapshot_id)
    items = [lookup_question(upstreams, snapshot, question, keyword_query(question)) for question in questions]
    events: list[dict] = []
    candidates: dict[str, Evidence] = {}
    for index, item in enumerate(items, 1):
        candidates.update(item.candidates)
        event(events, "search", f"子问 {index} 以「{item.query}」首查，返回 {len(item.candidates)} 条候选证据。",
              list(item.candidates))
    verified = verified_round(upstreams, snapshot, candidates, [], events)
    return {
        "snapshot": snapshot,
        "retrieved": [replace(item, candidates={key: verified[key] for key in item.candidates}) for item in items],
        "events": events,
    }


def send_questions(upstreams: Upstreams, selected_model: str,
                   items: list[tuple[int, RetrievedQuestion]]) -> ModelReply:
    questions = [
        {
            "index": index,
            "question": item.question,
            "known_user_gap": item.clarification,
            "evidence": [
                {
                    "evidence_id": record.evidence_id,
                    "original_text": record.original_text,
                    "document": record.document.title,
                    "version": record.version.version_label,
                }
                for record in item.candidates.values()
            ],
        }
        for index, item in items
    ]
    return upstreams.chat(selected_model, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"questions": questions}, ensure_ascii=False)},
    ])


def read_drafts(reply: ModelReply, expected: set[int]) -> dict[int, DraftAnswer]:
    content = reply.content
    fenced = re.fullmatch(r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", content, re.IGNORECASE | re.DOTALL)
    try:
        draft = ModelDraft.model_validate_json(fenced[1] if fenced else content)
    except ValidationError as error:
        raise ServiceError(502, "invalid_model_answer", "模型未返回可解析的分项回答。") from error
    indexed = {answer.index: answer for answer in draft.answers}
    if len(draft.answers) != len(expected) or set(indexed) != expected:
        raise ServiceError(502, "invalid_model_answer", "模型没有为每个请求的子问返回唯一一项回答。")
    return indexed


def log_model(events: list[dict], reply: ModelReply, *, revised: bool = False) -> None:
    stage = "补查后" if revised else "首轮"
    event(events, "model_call", f"{stage}调用 {reply.actual_model}，编号 {reply.call_id}，耗时 {reply.latency_ms} ms。", [])
    events[-1].update(call_id=reply.call_id, latency_ms=reply.latency_ms)


def call_model(state: State) -> dict:
    upstreams, request = state["upstreams"], state["request"]
    items = list(enumerate(state["retrieved"], 1))
    models = upstreams.model_menu().models
    reply = send_questions(upstreams, request.selected_model, items)
    is_mock = reply.actual_model == "mock" or any(
        model.id == reply.actual_model and model.kind == "mock" for model in models
    )
    events = state["events"].copy()
    log_model(events, reply)
    return {
        "models": models,
        "actual_model": reply.actual_model,
        "is_mock": is_mock,
        "drafts": {} if is_mock else read_drafts(reply, {index for index, _ in items}),
        "events": events,
    }


def valid_citations(item: RetrievedQuestion, draft: DraftAnswer | None) -> list[str]:
    if not draft or not draft.evidence_ids:
        return []
    answer = draft.text.strip(" ?？。")
    if answer in {item.question.strip(" ?？。"), "结论或缺口", "具体答案或证据缺口"}:
        return []
    if not all(key in item.candidates for key in draft.evidence_ids):
        return []
    return list(dict.fromkeys(draft.evidence_ids))


def choose_followup(state: State) -> dict:
    if not state["request"].enable_followup:
        return {"followup": None}
    for index, item in enumerate(state["retrieved"], 1):
        draft = state["drafts"].get(index)
        if item.clarification or (draft and draft.needs_input and not draft.evidence_ids):
            continue
        if RELATED_CUES.search(item.question) and item.candidates:
            lead = next(iter(item.candidates.values()))
            return {"followup": FollowUp(index, "relation", lead.clause_id)}
        if valid_citations(item, draft):
            continue
        prefix = DOCUMENT_PREFIX.match(item.question)
        if prefix and VERSION_CUES.search(item.question) and (draft or not item.candidates):
            return {"followup": FollowUp(index, "version", prefix[1])}
        if draft and draft.followup_query and draft.followup_query != item.query:
            return {"followup": FollowUp(index, "search", draft.followup_query)}
    return {"followup": None}


def retrieve_related(upstreams: Upstreams, snapshot: Snapshot, plan: FollowUp,
                     events: list[dict]) -> tuple[dict[str, Evidence], list[Relation]]:
    relations = upstreams.relations(snapshot, plan.target)
    refs = list(dict.fromkeys(ref for relation in relations for ref in relation.evidence_ids))
    verified = verified_round(upstreams, snapshot, {}, refs, events)
    supported = [
        relation for relation in relations
        if set(relation.evidence_ids) <= verified.keys()
        and {relation.from_clause_id, relation.to_clause_id}
        <= {verified[key].clause_id for key in relation.evidence_ids}
    ]
    return verified, supported


def retrieve_version(upstreams: Upstreams, snapshot: Snapshot, plan: FollowUp,
                     item: RetrievedQuestion) -> RetrievedQuestion:
    versions = upstreams.versions(snapshot, plan.target)
    year = REQUESTED_YEAR.search(item.question)
    if year:
        versions = [version for version in versions
                    if year[0] in version.version_id or year[0] in (version.version_label or "")]
    if len(versions) > 1:
        choices = "、".join(version.version_label or version.version_id for version in versions)
        return replace(item, clarification=f"请指定法规版本。候选：{choices}。")
    if not versions:
        return replace(item, candidates={})
    query = "施行" if re.search(r"施行|生效", item.question) else item.query
    return lookup_question(upstreams, snapshot, item.question, query, version_id=versions[0].version_id)


def supplement(state: State) -> dict:
    plan = state["followup"]
    assert plan is not None
    upstreams, snapshot = state["upstreams"], state["snapshot"]
    items = state["retrieved"].copy()
    item = items[plan.index - 1]
    events = state["events"].copy()
    relations: list[Relation] = []
    clarification = item.clarification
    if plan.action == "relation":
        extra, relations = retrieve_related(upstreams, snapshot, plan, events)
        action = f"沿条款 {plan.target} 查关联"
    else:
        result = (
            retrieve_version(upstreams, snapshot, plan, item) if plan.action == "version"
            else lookup_question(upstreams, snapshot, item.question, plan.target)
        )
        extra = verified_round(upstreams, snapshot, result.candidates, [], events)
        clarification = result.clarification
        action = f"查「{plan.target}」的版本与条款" if plan.action == "version" else f"以「{plan.target}」补检"

    added_refs = [key for key in extra if key not in item.candidates]
    event(events, "follow_up", f"子问 {plan.index} {action}，新增 {len(added_refs)} 条已回查原文。", added_refs)
    updated = replace(item, candidates={**item.candidates, **extra}, clarification=clarification)
    items[plan.index - 1] = updated
    drafts = state["drafts"].copy()
    if added_refs and not state["is_mock"] and not clarification:
        reply = send_questions(upstreams, state["request"].selected_model, [(plan.index, updated)])
        if reply.actual_model != state["actual_model"]:
            raise ServiceError(502, "gateway_model_changed", "首轮和补查实际使用的模型不同。")
        drafts.update(read_drafts(reply, {plan.index}))
        log_model(events, reply, revised=True)
    return {"retrieved": items, "drafts": drafts, "events": events, "relations": relations}


def build_graph(evidence: dict[str, Evidence], answer_refs: list[str], relations: list[Relation]) -> dict:
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}
    relation_refs = [key for relation in relations for key in relation.evidence_ids]
    for key in dict.fromkeys([*answer_refs, *relation_refs]):
        record = evidence[key]
        version_id = f"version:{record.version.version_id}"
        clause_id = f"clause:{record.clause_id}"
        nodes[version_id] = {"id": version_id, "name": record.document.title}
        nodes[clause_id] = {"id": clause_id, "name": f"{record.document.title} · {record.article_no}"}
        edge = edges.setdefault((version_id, clause_id, "包含"), {
            "from": version_id, "to": clause_id, "relation": "包含", "status": "confirmed", "evidence_ids": [],
        })
        edge["evidence_ids"].append(key)
    for relation in relations:
        source, target = f"clause:{relation.from_clause_id}", f"clause:{relation.to_clause_id}"
        edge = edges.setdefault((source, target, relation.relation_type), {
            "from": source, "to": target, "relation": relation.relation_type,
            "status": relation.review_status, "evidence_ids": [],
        })
        edge["evidence_ids"] = list(dict.fromkeys(edge["evidence_ids"] + relation.evidence_ids))
    return {"nodes": list(nodes.values()), "edges": list(edges.values())}


def answer_item(item: RetrievedQuestion, draft: DraftAnswer | None, is_mock: bool,
                related_refs: set[str]) -> tuple[str, str, list[str]]:
    if item.clarification:
        return "needs_input", item.clarification, []
    if draft and draft.needs_input and not draft.evidence_ids:
        return "needs_input", draft.needs_input, []
    asks_for_relation = bool(RELATED_CUES.search(item.question))
    if asks_for_relation and not related_refs:
        return "insufficient", "仍缺已回查的关联条款依据。", list(item.candidates) if is_mock else []
    if is_mock and item.candidates:
        return "insufficient", "已展示查回的候选原文。模拟模型仅用于联调，结论待验证。", list(item.candidates)
    refs = valid_citations(item, draft)
    if asks_for_relation and not related_refs.intersection(refs):
        return "insufficient", "模型未引用已查回的目标关联条款。", []
    if refs and draft is not None:
        return "supported", draft.text, refs
    message = "模型未提供本子问可回查的依据。" if item.candidates else "本次检索未找到可用于这个子问的证据。"
    return "insufficient", message, []


def assemble(state: State) -> dict:
    request = state["request"]
    followup = state["followup"]
    relations = state.get("relations", [])
    answers = []
    evidence = {}
    graph_refs: list[str] = []
    for index, item in enumerate(state["retrieved"], 1):
        evidence.update(item.candidates)
        related_refs = set()
        if followup and followup.index == index:
            related_refs = {
                key for relation in relations if relation.review_status == "confirmed"
                for key in relation.evidence_ids if item.candidates[key].clause_id == relation.to_clause_id
            }
        status, text, refs = answer_item(
            item, state["drafts"].get(index), state["is_mock"], related_refs,
        )
        answers.append({"subquestion": item.question, "status": status, "text": text, "evidence_ids": refs})
        graph_refs.extend(refs)
    return {"session": {
        "schema_version": "0.1-draft",
        "source": "mock" if state["is_mock"] else "live",
        "models": [
            {"id": model.id, "label": model.label, "available": model.status == "available"}
            for model in state["models"]
        ],
        "run_id": uuid4().hex,
        "question": request.question,
        "selected_model": request.selected_model,
        "actual_model": state["actual_model"],
        "events": state["events"],
        "answers": answers,
        "evidence": [record.model_dump(mode="json") for record in evidence.values()],
        "graph": build_graph(evidence, graph_refs, relations),
        "followup_count": int(followup is not None),
        **state["snapshot"].model_dump(),
    }}


builder = StateGraph(State)
builder.add_node("retrieve", retrieve)
builder.add_node("call_model", call_model)
builder.add_node("choose_followup", choose_followup)
builder.add_node("supplement", supplement)
builder.add_node("assemble", assemble)
builder.add_edge(START, "retrieve")
builder.add_edge("retrieve", "call_model")
builder.add_edge("call_model", "choose_followup")
builder.add_conditional_edges("choose_followup", lambda state: "supplement" if state["followup"] else "assemble")
builder.add_edge("supplement", "assemble")
builder.add_edge("assemble", END)
workflow = builder.compile()
