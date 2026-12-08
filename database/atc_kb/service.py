"""Knowledge query interface shared by callers and transport adapters."""

from contextlib import nullcontext
from functools import lru_cache, wraps
from typing import Callable, Concatenate, ParamSpec, Protocol, TypeVar

from pydantic import TypeAdapter, ValidationError

from .contracts import (
    Direction, Document, Evidence, EvidenceBatchRequest, EvidenceBatchResponse, EvidenceBatchResult, EvidenceResponse,
    FieldIssue, Hit, Identifier, KBError, LookupChoice, LookupRequest, LookupResponse, LookupResult, LookupScope,
    Relation, RelationsResponse, SearchFilters, SearchRequest, SearchResponse, SearchResult, Sha256, Snapshot,
    Text, Version, VersionsResponse, field_issues, normalize,
)
from .lookup import interpret_query, normalize_article
from .ranking import SearchCandidate, rank_candidates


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
QUERY_CACHE_SIZE = 64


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


def query_terms(query: str | None) -> tuple[str, ...]:
    return tuple(dict.fromkeys(normalize(query or "").split()))


class KnowledgeBase:
    def __init__(self, store: ReadStore):
        self.store = store
        self._cached_search = lru_cache(maxsize=QUERY_CACHE_SIZE)(self._search)
        self._cached_lookup = lru_cache(maxsize=QUERY_CACHE_SIZE)(self._lookup)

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

    def _evidence_by_id(self, snapshot_id: str, evidence_ids: tuple[str, ...]) -> dict[str, Evidence]:
        if not evidence_ids:
            return {}
        evidence_many = getattr(self.store, "evidence_many", None)
        if evidence_many is not None:
            return evidence_many(snapshot_id, evidence_ids)

        found = {}
        for identifier in evidence_ids:
            try:
                found[identifier] = self.store.evidence(snapshot_id, identifier)
            except KBError as error:
                if error.code != "evidence_not_found":
                    raise
        return found

    @with_read_session
    def evidence_batch(
        self, snapshot_id: str, request: EvidenceBatchRequest, *, expected_sha256: str | None = None,
    ) -> EvidenceBatchResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        identifiers = tuple(dict.fromkeys(request.evidence_ids))
        found = self._evidence_by_id(snapshot_id, identifiers)
        data = EvidenceBatchResult(
            items=tuple(found[identifier] for identifier in identifiers if identifier in found),
            missing_ids=tuple(identifier for identifier in identifiers if identifier not in found),
        )
        return EvidenceBatchResponse(snapshot=snapshot, data=data)

    @with_read_session
    def relations(
        self, snapshot_id: str, clause_id: str, direction: Direction = "both", *, expected_sha256: str | None = None,
    ) -> RelationsResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        identifier = validate_argument(ID_ARGUMENT, "clause_id", clause_id)
        direction = validate_argument(DIRECTION_ARGUMENT, "direction", direction)
        return RelationsResponse(snapshot=snapshot, data=self.store.relations(snapshot_id, identifier, direction))

    def _candidates(
        self, snapshot: Snapshot, filters: SearchFilters, *, has_terms: bool, normalized_article_no: str | None = None,
    ) -> tuple[SearchCandidate, ...]:
        snapshot_id = snapshot.snapshot_id
        if normalized_article_no is not None:
            article_candidates = getattr(self.store, "article_candidates", None)
            if article_candidates is not None:
                records = article_candidates(
                    snapshot, normalized_article_no, document_id=filters.document_id, version_id=filters.version_id,
                )
                return tuple(SearchCandidate.from_evidence(record) for record in records)

        if has_terms and normalized_article_no is None:
            search_candidates = getattr(self.store, "search_candidates", None)
            if search_candidates is not None:
                return search_candidates(snapshot_id, filters)

        matching_candidates = getattr(self.store, "matching_candidates", None)
        if matching_candidates is not None:
            records = matching_candidates(snapshot_id, filters, normalized_article_no=normalized_article_no)
            return tuple(SearchCandidate.from_evidence(record) for record in records)

        candidates = self.store.candidates(snapshot_id, filters)
        anchor = filters.related_to_clause_id
        if anchor is not None:
            links = self.store.relations(snapshot_id, anchor, "both")
            neighbors = {identifier for link in links for identifier in (link.from_clause_id, link.to_clause_id)}
            neighbors.discard(anchor)
            candidates = tuple(row for row in candidates if row.clause_id in neighbors)
        if normalized_article_no is not None:
            candidates = tuple(row for row in candidates if normalize_article(row.article_no) == normalized_article_no)
        return tuple(SearchCandidate.from_evidence(record) for record in candidates)

    def _rank_hits(
        self, snapshot_id: str, candidates: tuple[SearchCandidate, ...], terms: tuple[str, ...], structured: bool,
        synonyms: dict[str, list[str]], top_k: int,
    ) -> tuple[Hit, ...]:
        ranked = rank_candidates(candidates, terms, structured, synonyms, top_k)
        needed = tuple(candidate.evidence_id for candidate, _ in ranked if candidate.evidence is None)
        found = self._evidence_by_id(snapshot_id, needed)
        hits = []
        for rank, (candidate, match) in enumerate(ranked, start=1):
            evidence = candidate.evidence if candidate.evidence is not None else found.get(candidate.evidence_id)
            if evidence is None:
                raise KBError("evidence_not_found", f"找不到证据 {candidate.evidence_id}")
            hits.append(Hit(rank=rank, evidence=evidence, match=match))
        return tuple(hits)

    @with_read_session
    def search(
        self, snapshot_id: str, request: SearchRequest, *, expected_sha256: str | None = None,
    ) -> SearchResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        return self._cached_search(snapshot, request)

    def _search(self, snapshot: Snapshot, request: SearchRequest) -> SearchResponse:
        snapshot_id = snapshot.snapshot_id
        structured = request.mode == "structured"
        terms = query_terms(request.query)
        synonyms = self.store.synonyms(snapshot_id) if structured and terms and snapshot.counts.synonyms else {}
        candidates = self._candidates(snapshot, request.filters, has_terms=bool(terms))
        hits = self._rank_hits(snapshot_id, candidates, terms, structured, synonyms, request.top_k)
        return SearchResponse(snapshot=snapshot, data=SearchResult(request=request, hits=hits))

    @with_read_session
    def lookup(
        self, snapshot_id: str, request: LookupRequest, *, expected_sha256: str | None = None,
    ) -> LookupResponse:
        snapshot = self.snapshot(snapshot_id, expected_sha256=expected_sha256)
        return self._cached_lookup(snapshot, request)

    def _lookup(self, snapshot: Snapshot, request: LookupRequest) -> LookupResponse:
        snapshot_id = snapshot.snapshot_id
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
        terms = query_terms(keywords)
        candidates = self._candidates(snapshot, filters, has_terms=bool(terms), normalized_article_no=article_no)
        if named_ids is not None and len(named_ids) > 1:
            candidates = tuple(row for row in candidates if row.document.document_id in named_ids)

        if article_no is not None or (named_ids is not None and len(named_ids) > 1):
            # Decide the scope with all eligible records before applying top_k.
            choices = {
                (row.document.document_id, row.version_id if article_no else None): row
                for row in candidates
            }
            if len(choices) > 1:
                return response(choices=tuple(
                    LookupChoice(
                        document_id=document_id, document_title=record.document.title,
                        version_id=version_id, version_label=record.version_label if version_id else None,
                    )
                    for (document_id, version_id), record in sorted(choices.items())
                ))
            if choices:
                (document_id, version_id), = choices
                scope = scope.model_copy(update={
                    "document_id": document_id, "version_id": version_id or scope.version_id,
                })

        synonyms = self.store.synonyms(snapshot_id) if terms and snapshot.counts.synonyms else {}
        return response(hits=self._rank_hits(snapshot_id, candidates, terms, True, synonyms, request.top_k))
