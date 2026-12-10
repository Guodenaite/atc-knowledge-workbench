"""Request and partial response schemas for the team's HTTP contracts."""

from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
ModelId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]
T = TypeVar("T")


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
    selected_model: ModelId
    snapshot_id: Identifier
    enable_followup: StrictBool = False


class ClarifyRequest(ChatRequest):
    content_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    document_id: Identifier
    version_id: Identifier | None = None
    previous_run_id: Identifier
    subquestion_index: int = Field(strict=True, ge=1, le=8)


class Snapshot(BaseModel):
    snapshot_id: Identifier
    content_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Document(BaseModel):
    model_config = ConfigDict(extra="allow")

    title: Text


class Version(BaseModel):
    model_config = ConfigDict(extra="allow")

    version_id: Identifier
    version_label: str | None
    source_url: Text


class Locator(BaseModel):
    page: int | None = None
    paragraph: str | None = None


class Evidence(BaseModel):
    model_config = ConfigDict(extra="allow")

    evidence_id: Identifier
    clause_id: Identifier
    article_no: Text
    original_text: str = Field(min_length=1)
    document: Document
    version: Version
    locator: Locator


class EvidenceBatch(BaseModel):
    items: list[Evidence]
    missing_ids: list[Identifier]


class Relation(BaseModel):
    from_clause_id: Identifier
    to_clause_id: Identifier
    relation_type: Text
    evidence_ids: list[Identifier] = Field(min_length=1)
    review_status: Literal["confirmed", "pending"]


class HitMatch(BaseModel):
    text_terms: list[str] = Field(default_factory=list)
    metadata_terms: list[str] = Field(default_factory=list)
    synonyms: list[dict[str, str]] = Field(default_factory=list)


class Hit(BaseModel):
    evidence: Evidence
    match: HitMatch | None = None


class SearchResult(BaseModel):
    hits: list[Hit]


class Choice(BaseModel):
    document_id: Identifier
    document_title: Text
    version_id: Identifier | None = None
    version_label: str | None = None


class LookupScope(BaseModel):
    document_id: Identifier | None = None


class LookupResult(SearchResult):
    status: Literal["matched", "needs_input", "no_match"]
    choices: list[Choice]
    scope: LookupScope | None = None


class SnapshotResult(BaseModel, Generic[T]):
    snapshot: Snapshot
    data: T


class ModelInfo(BaseModel):
    id: ModelId
    label: Text
    kind: Literal["cloud", "local", "sft", "mock"]
    status: Literal["available", "missing_key", "unreachable"]


class ModelMenu(BaseModel):
    models: list[ModelInfo]


class ModelReply(BaseModel):
    actual_model: ModelId
    call_id: Text
    content: Text
    latency_ms: int


class DraftAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(strict=True, ge=1)
    text: Text
    evidence_ids: list[Identifier]
    needs_input: Text | None = None
    followup_query: Annotated[Text, Field(max_length=2048)] | None = None
    public_quote: Annotated[Text, Field(max_length=1800)] | None = None


class ModelDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[DraftAnswer]
