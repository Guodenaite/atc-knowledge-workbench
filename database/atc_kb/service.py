"""Knowledge query interface shared by callers and transport adapters."""

from contextlib import nullcontext
from functools import wraps
from heapq import nsmallest
from operator import itemgetter
from typing import Callable, Concatenate, Iterator, ParamSpec, Protocol, TypeVar

from pydantic import TypeAdapter, ValidationError

from .contracts import (
    Direction, Document, Evidence, EvidenceResponse, FieldIssue, Hit, Identifier, KBError, LookupChoice,
    LookupRequest, LookupResponse, LookupResult, LookupScope, Match, Relation, RelationsResponse, SearchFilters,
    SearchRequest, SearchResponse, SearchResult, Sha256, Snapshot, Synonym, Text, Version, VersionsResponse,
    field_issues, normalize,
)
from .lookup import interpret_query, normalize_article


class ReadStore(Protocol):
    def snapshot(self, snapshot_id: str) -> Snapshot: ...
    def documents(self, snapshot_id: str) -> tuple[Document, ...]: ...
    def versions(self, snapshot_id: str, document_id: str) -> tuple[Version, ...]: ...
    def evidence(self, snapshot_id: str, evidence_id: str) -> Evidence: ...
    def candidates(self, snapshot_id: str, filters: SearchFilters) -> tuple[Evidence, ...]: ...
    def relations(self, snapshot_id: str, clause_id: str, direction: Direction) -> tuple[Relation, ...]: ...
    def synonyms(self, snapshot_id: str) -> dict[str, list[str]]: ...


ARG = TypeVar("ARG")
P = ParamSpec("P")
R = TypeVar("R")
ID_ARGUMENT = TypeAdapter(Identifier)
SHA_ARGUMENT = TypeAdapter(Sha256)
TEXT_ARGUMENT = TypeAdapter(Text)
DIRECTION_ARGUMENT = TypeAdapter(Direction)


def with_read_session(
    method: Callable[Concatenate["KnowledgeBase", P], R],
) -> Callable[Concatenate["KnowledgeBase", P], R]:
    @wraps(method)
    def scoped(kb: "KnowledgeBase", /, *args: P.args, **kwargs: P.kwargs) -> R:
        read_session = getattr(kb.store, "read_session", nullcontext)
        with read_session():
            return method(kb, *args, **kwargs)
    return scoped


def validate_argument(adapter: TypeAdapter[ARG], name: str, value: object) -> ARG:
    try:
        return adapter.validate_python(value, strict=True)
    except ValidationError as error:
        issues = tuple(
            FieldIssue(path=f"/{name}", code=issue.code, message=issue.message)
            for issue in field_issues(error)
        )
        raise KBError("invalid_request", f"参数 {name} 无效", issues) from None


def match_evidence(
    evidence: Evidence, terms: tuple[str, ...], structured: bool, synonyms: dict[str, list[str]],
) -> Match:
    body = normalize(f"{evidence.article_no}\n{evidence.original_text}")
    text_terms = tuple(term for term in terms if term in body)
    if not structured:
        return Match(text_terms=text_terms, metadata_terms=(), synonyms=())

    metadata = "\n".join(normalize(value) for value in (
        evidence.document.title, *evidence.document.aliases, evidence.version.version_label,
        evidence.applies_to, evidence.conditions, evidence.exceptions,
    ) if value)
    metadata_terms = tuple(term for term in terms if term in metadata)
    expansions = tuple(
        Synonym(term=term, expansion=expansion)
        for term in terms for expansion in synonyms.get(term, [])
        if expansion in body or expansion in metadata
    )
    return Match(text_terms=text_terms, metadata_terms=metadata_terms, synonyms=expansions)


def query_terms(query: str | None) -> tuple[str, ...]:
    return tuple(dict.fromkeys(normalize(query or "").split()))


def rank_hits(
    candidates: tuple[Evidence, ...], terms: tuple[str, ...], structured: bool,
    synonyms: dict[str, list[str]], top_k: int,
) -> tuple[Hit, ...]:
    def scored() -> Iterator[tuple[tuple[int, int, str], Evidence, Match]]:
        if not terms:
            match = Match(text_terms=(), metadata_terms=(), synonyms=())
            for record in candidates:
                yield (0, 0, record.evidence_id), record, match
            return

        for record in candidates:
            match = match_evidence(record, terms, structured, synonyms)
            covered = set(match.text_terms) | set(match.metadata_terms) | {synonym.term for synonym in match.synonyms}
            if covered:
                rank_key = (-len(covered), -len(match.text_terms), record.evidence_id)
                yield rank_key, record, match

    if top_k < len(candidates):
        ranked = nsmallest(top_k, scored(), key=itemgetter(0))
    else:
        ranked = sorted(scored(), key=itemgetter(0))
    return tuple(
        Hit(rank=rank, evidence=record, match=match)
        for rank, (_, record, match) in enumerate(ranked, start=1)
    )


class KnowledgeBase:
    def __init__(self, store: ReadStore):
        self.store = store

    def snapshot(self, snapshot_id: str, *, expected_sha256: str | None = None) -> Snapshot:
        identifier = validate_argument(ID_ARGUMENT, "snapshot_id", snapshot_id)
        if expected_sha256 is not None:
            validate_argument(SHA_ARGUMENT, "expected_sha256", expected_sha256)
        snapshot = self.store.snapshot(identifier)
        if expected_sha256 is not None and expected_sha256 != snapshot.content_sha256:
            raise KBError("snapshot_mismatch", f"快照 {snapshot_id} 的内容摘要与请求不一致")
        return snapshot

    @with_read_session
    def versions(
        self, snapshot_id: str, document: str, *, expected_sha256: str | None = None,
    ) -> VersionsResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        document = validate_argument(TEXT_ARGUMENT, "document", document)
        documents = self.store.documents(snapshot_id)
        exact = next((row for row in documents if row.document_id == document), None)
        if exact is not None:
            return VersionsResponse(snapshot=snapshot, data=self.store.versions(snapshot_id, exact.document_id))

        name = normalize(document)
        matches = sorted(
            row.document_id for row in documents
            if name in {normalize(label) for label in (row.title, *row.aliases)}
        )
        if not matches:
            raise KBError("document_not_found", f"找不到文件 {document}")
        if len(matches) > 1:
            issues = tuple(
                FieldIssue(path="/document", code="candidate_document_id", message=identifier)
                for identifier in matches
            )
            raise KBError("ambiguous_document", "文件名对应多个文件，请使用文件编号", issues)
        return VersionsResponse(snapshot=snapshot, data=self.store.versions(snapshot_id, matches[0]))

    @with_read_session
    def evidence(
        self, snapshot_id: str, evidence_id: str, *, expected_sha256: str | None = None,
    ) -> EvidenceResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        identifier = validate_argument(ID_ARGUMENT, "evidence_id", evidence_id)
        return EvidenceResponse(snapshot=snapshot, data=self.store.evidence(snapshot_id, identifier))

    @with_read_session
    def relations(
        self, snapshot_id: str, clause_id: str, direction: Direction = "both", *, expected_sha256: str | None = None,
    ) -> RelationsResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        identifier = validate_argument(ID_ARGUMENT, "clause_id", clause_id)
        direction = validate_argument(DIRECTION_ARGUMENT, "direction", direction)
        return RelationsResponse(snapshot=snapshot, data=self.store.relations(snapshot_id, identifier, direction))

    def _candidates(
        self, snapshot_id: str, filters: SearchFilters, *, normalized_article_no: str | None = None,
    ) -> tuple[Evidence, ...]:
        matching_candidates = getattr(self.store, "matching_candidates", None)
        if matching_candidates is not None:
            return matching_candidates(snapshot_id, filters, normalized_article_no=normalized_article_no)

        candidates = self.store.candidates(snapshot_id, filters)
        anchor = filters.related_to_clause_id
        if anchor is not None:
            links = self.store.relations(snapshot_id, anchor, "both")
            neighbors = {identifier for link in links for identifier in (link.from_clause_id, link.to_clause_id)}
            neighbors.discard(anchor)
            candidates = tuple(row for row in candidates if row.clause_id in neighbors)
        if normalized_article_no is not None:
            candidates = tuple(row for row in candidates if normalize_article(row.article_no) == normalized_article_no)
        return candidates

    @with_read_session
    def search(
        self, snapshot_id: str, request: SearchRequest, *, expected_sha256: str | None = None,
    ) -> SearchResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        structured = request.mode == "structured"
        terms = query_terms(request.query)
        synonyms = self.store.synonyms(snapshot_id) if structured and terms and snapshot.counts.synonyms else {}
        candidates = self._candidates(snapshot_id, request.filters)
        hits = rank_hits(candidates, terms, structured, synonyms, request.top_k)
        return SearchResponse(snapshot=snapshot, data=SearchResult(request=request, hits=hits))

    @with_read_session
    def lookup(
        self, snapshot_id: str, request: LookupRequest, *, expected_sha256: str | None = None,
    ) -> LookupResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        article_no, keywords, named = interpret_query(request.query, self.store.documents(snapshot_id))
        scope = LookupScope(
            document_id=request.document_id, version_id=request.version_id, article_no=article_no, keywords=keywords,
        )

        def response(choices: tuple[LookupChoice, ...] = (), hits: tuple[Hit, ...] = ()) -> LookupResponse:
            if choices:
                status = "needs_input"
            elif hits:
                status = "matched"
            else:
                status = "no_match"
            data = LookupResult(request=request, scope=scope, status=status, choices=choices, hits=hits)
            return LookupResponse(snapshot=snapshot, data=data)

        named_ids = None
        if named is not None:
            named_ids = {doc.document_id for doc in named if request.document_id in (None, doc.document_id)}
            if not named_ids:
                return response()
            if len(named_ids) == 1:
                scope = scope.model_copy(update={"document_id": next(iter(named_ids))})

        filters = SearchFilters(document_id=scope.document_id, version_id=scope.version_id)
        candidates = self._candidates(snapshot_id, filters, normalized_article_no=article_no)
        if named_ids is not None and len(named_ids) > 1:
            candidates = tuple(row for row in candidates if row.document.document_id in named_ids)

        if article_no is not None or (named_ids is not None and len(named_ids) > 1):
            # Decide the scope with all eligible records before applying top_k.
            choices = {
                (row.document.document_id, row.version.version_id if article_no else None): row
                for row in candidates
            }
            if len(choices) > 1:
                return response(choices=tuple(
                    LookupChoice(
                        document_id=document_id, document_title=record.document.title,
                        version_id=version_id, version_label=record.version.version_label if version_id else None,
                    )
                    for (document_id, version_id), record in sorted(choices.items())
                ))
            if choices:
                (document_id, version_id), = choices
                scope = scope.model_copy(update={
                    "document_id": document_id, "version_id": version_id or scope.version_id,
                })

        terms = query_terms(keywords)
        synonyms = self.store.synonyms(snapshot_id) if terms and snapshot.counts.synonyms else {}
        return response(hits=rank_hits(candidates, terms, True, synonyms, request.top_k))
