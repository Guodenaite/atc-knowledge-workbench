"""Request, response, and error contracts shared by the desktop (6), the agent (5), and the gateway (4).

The error shape matches the knowledge base (database/atc_kb): {"error": {"code", "message", "issues"}}.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError


ModelKind = Literal["cloud", "local", "sft", "mock"]
ModelStatus = Literal["available", "missing_key", "unreachable"]
Role = Literal["system", "user", "assistant"]
ModelId = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelInfo(ContractModel):
    """One entry of the desktop model menu."""

    id: ModelId
    label: str
    kind: ModelKind
    status: ModelStatus
    web_search: bool = False


class ModelsResponse(ContractModel):
    models: tuple[ModelInfo, ...]


class Message(ContractModel):
    role: Role
    content: Annotated[str, Field(min_length=1)]


class ChatRequest(ContractModel):
    model: ModelId
    messages: Annotated[tuple[Message, ...], Field(min_length=1, max_length=64)]
    temperature: Annotated[float, Field(ge=0, le=2)] | None = None
    max_tokens: Annotated[int, Field(ge=1, le=8192)] | None = None


class WebQuestion(ContractModel):
    model: ModelId
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]


class Usage(ContractModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ChatResponse(ContractModel):
    call_id: str
    actual_model: ModelId
    content: str
    latency_ms: int
    usage: Usage | None = None


class WebSource(ContractModel):
    title: str
    url: str


class WebAnswer(ChatResponse):
    upstream_model: str
    searched: bool
    sources: tuple[WebSource, ...]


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


class GatewayError(Exception):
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
