"""Reads models.toml. The file names environment variables for keys; it never holds a key itself."""

from pathlib import Path
import tomllib
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError, model_validator

from .contracts import ContractModel, GatewayError, ModelId, ModelKind, field_issues


Provider = Literal["openai_compatible", "mock"]


class ModelSpec(ContractModel):
    id: ModelId
    label: Annotated[str, Field(min_length=1)]
    kind: ModelKind
    provider: Provider
    base_url: str | None = None
    model: str | None = None
    api_key_env: str | None = None
    timeout_seconds: Annotated[float, Field(gt=0, le=600)] = 120
    extra_body: dict[str, Any] = {}
    web_search: Literal["dashscope", "deepseek"] | None = None

    @model_validator(mode="after")
    def require_endpoint(self) -> "ModelSpec":
        if self.provider == "openai_compatible" and not (self.base_url and self.model):
            raise ValueError("openai_compatible models need base_url and model")
        if self.web_search and (self.kind != "cloud" or self.provider != "openai_compatible"):
            raise ValueError("web_search requires a cloud model")
        return self


class GatewayConfig(ContractModel):
    models: Annotated[tuple[ModelSpec, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_ids(self) -> "GatewayConfig":
        ids = [spec.id for spec in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("model ids must be unique")
        return self


def load_config(path: Path) -> GatewayConfig:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise GatewayError("invalid_config", f"无法读取配置文件 {path}：{error}") from None
    except tomllib.TOMLDecodeError as error:
        raise GatewayError("invalid_config", f"配置文件 {path} 不是有效的 TOML：{error}") from None
    try:
        return GatewayConfig.model_validate(raw)
    except ValidationError as error:
        raise GatewayError("invalid_config", f"配置文件 {path} 字段校验失败", field_issues(error)) from None
