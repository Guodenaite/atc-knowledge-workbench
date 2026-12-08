"""Data and error contracts shared by Python and HTTP callers."""

from datetime import date
from typing import Annotated, Generic, Literal, Self, TypeVar
import unicodedata
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator


def normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().strip()


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("must contain non-whitespace text")
    return value


def source_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.hostname or any(c.isspace() for c in value):
        raise ValueError("must be an absolute HTTP or HTTPS source URL")
    return value


Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
Sha256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, pattern=r"\S"), AfterValidator(nonblank)]
SourceUrl = Annotated[Text, Field(json_schema_extra={"format": "uri"}), AfterValidator(source_url)]
QueryText = Annotated[Text, Field(max_length=2048)]
SearchLimit = Annotated[int, Field(ge=1, le=100, strict=True)]
SearchMode = Literal["text", "structured"]
DatasetKind = Literal["sample", "official"]
Direction = Literal["outgoing", "incoming", "both"]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, json_schema_serialization_defaults_required=True)


class FieldIssue(ContractModel):
    path: str
    code: str
    message: str


class ErrorBody(ContractModel):
    code: str
    message: str
    issues: tuple[FieldIssue, ...] = ()


class ErrorResponse(ContractModel):
    error: ErrorBody


class KBError(Exception):
    """The code is for program control; the message is for people."""

    def __init__(self, code: str, message: str, issues: tuple[FieldIssue, ...] = ()) -> None:
        super().__init__(message)
        self.response = ErrorResponse(error=ErrorBody(code=code, message=message, issues=issues))

    @property
    def code(self) -> str:
        return self.response.error.code


def field_issues(error: ValidationError) -> tuple[FieldIssue, ...]:
    return tuple(
        FieldIssue(
            path="".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in item["loc"]),
            code=item["type"],
            message=item["msg"],
        )
        for item in error.errors(include_url=False, include_input=False, include_context=False)
    )


class Locator(ContractModel):
    model_config = ConfigDict(
        json_schema_extra={
            "anyOf": [
                {"required": ["page"], "properties": {"page": {"type": "integer"}}},
                {"required": ["paragraph"], "properties": {"paragraph": {"type": "string"}}},
            ]
        }
    )
    page: Annotated[int, Field(ge=1, strict=True)] | None = None
    paragraph: Text | None = None

    @model_validator(mode="after")
    def require_position(self) -> Self:
        if self.page is None and self.paragraph is None:
            raise ValueError("provide a page or paragraph")
        return self


class Document(ContractModel):
    document_id: Identifier
    title: Text
    aliases: tuple[Text, ...] = ()


class Version(ContractModel):
    version_id: Identifier
    document_id: Identifier
    version_label: Text | None = None
    issuer: Text | None = None
    published_on: date | None = None
    effective_on: date | None = None
    checked_on: date | None = None
    source_url: SourceUrl


class Clause(ContractModel):
    clause_id: Identifier
    version_id: Identifier
    article_no: Text
    applies_to: Text | None = None
    conditions: Text | None = None
    exceptions: Text | None = None


class EvidenceSource(ContractModel):
    evidence_id: Identifier
    clause_id: Identifier
    original_text: Text
    locator: Locator


class Relation(ContractModel):
    relation_id: Identifier
    from_clause_id: Identifier
    to_clause_id: Identifier
    relation_type: Text
    evidence_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, json_schema_extra={"uniqueItems": True})]
    review_status: Literal["confirmed"] = "confirmed"

    @model_validator(mode="after")
    def distinct_evidence_ids(self) -> Self:
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("supporting evidence IDs must be unique")
        return self


class Synonym(ContractModel):
    term: Annotated[Text, Field(pattern=r"^\S+$")]
    expansion: Text


class SourceBundle(ContractModel):
    schema_version: Literal["1.0"]
    snapshot_id: Identifier
    dataset_kind: DatasetKind
    documents: tuple[Document, ...]
    versions: tuple[Version, ...]
    clauses: tuple[Clause, ...]
    evidence: tuple[EvidenceSource, ...]
    relations: tuple[Relation, ...] = ()
    synonyms: tuple[Synonym, ...] = ()


class Counts(ContractModel):
    documents: int
    versions: int
    clauses: int
    evidence: int
    relations: int
    synonyms: int


class Snapshot(ContractModel):
    snapshot_id: Identifier
    dataset_kind: DatasetKind
    schema_version: Literal["1.0"]
    content_sha256: Sha256
    counts: Counts


class Evidence(ContractModel):
    evidence_id: Identifier
    clause_id: Identifier
    article_no: Text
    original_text: Text
    locator: Locator
    document: Document
    version: Version
    applies_to: Text | None
    conditions: Text | None
    exceptions: Text | None


class EvidenceBatchRequest(ContractModel):
    evidence_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=100)]


class EvidenceBatchResult(ContractModel):
    items: tuple[Evidence, ...]
    missing_ids: tuple[Identifier, ...]


class SearchFilters(ContractModel):
    document_id: Identifier | None = None
    version_id: Identifier | None = None
    article_no: Text | None = None
    applies_to: Text | None = None
    condition: Text | None = None
    related_to_clause_id: Identifier | None = None


class SearchRequest(ContractModel):
    mode: SearchMode
    query: QueryText | None = None
    top_k: SearchLimit = 5
    filters: SearchFilters = Field(default_factory=SearchFilters)

    @model_validator(mode="after")
    def validate_mode(self) -> Self:
        filtered = bool(self.filters.model_dump(exclude_none=True))
        if self.mode == "text" and filtered:
            raise ValueError("metadata filters require mode=structured")
        if self.query is None and not filtered:
            raise ValueError("provide query or a structured filter")
        return self


class Match(ContractModel):
    text_terms: tuple[str, ...]
    metadata_terms: tuple[str, ...]
    synonyms: tuple[Synonym, ...]


class Hit(ContractModel):
    rank: int
    evidence: Evidence
    match: Match


class SearchResult(ContractModel):
    request: SearchRequest
    hits: tuple[Hit, ...]


class LookupRequest(ContractModel):
    query: QueryText
    top_k: SearchLimit = 5
    document_id: Identifier | None = None
    version_id: Identifier | None = None


class LookupScope(ContractModel):
    document_id: Identifier | None = None
    version_id: Identifier | None = None
    article_no: Text | None = None
    keywords: Text | None = None


class LookupChoice(ContractModel):
    document_id: Identifier
    document_title: Text
    version_id: Identifier | None = None
    version_label: Text | None = None


class LookupResult(ContractModel):
    request: LookupRequest
    scope: LookupScope
    status: Literal["matched", "needs_input", "no_match"]
    choices: tuple[LookupChoice, ...]
    hits: tuple[Hit, ...]


T = TypeVar("T")


class Result(ContractModel, Generic[T]):
    snapshot: Snapshot
    data: T


SearchResponse = Result[SearchResult]
LookupResponse = Result[LookupResult]
VersionsResponse = Result[tuple[Version, ...]]
EvidenceResponse = Result[Evidence]
EvidenceBatchResponse = Result[EvidenceBatchResult]
RelationsResponse = Result[tuple[Relation, ...]]
