from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class ResourceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Knowledge(ResourceModel):
    name: str = Field(min_length=1, max_length=150)
    description: str = ""
    status: Literal["active", "disabled"] = "active"
    agent_ids: list[str] = Field(default_factory=list)


class Mcp(ResourceModel):
    name: str = Field(min_length=1, max_length=150)
    transport: Literal["streamable_http", "sse"] = "streamable_http"
    url: HttpUrl
    auth_type: Literal["none", "bearer", "header"] = "none"
    header_name: str = Field(default="Authorization", pattern=r"^[A-Za-z0-9-]+$")
    credential: str = ""
    enabled: bool = False


class ToolConfig(ResourceModel):
    description: str
    input_schema: dict[str, Any]
    agent_ids: list[str] = Field(default_factory=list)
    approval_policy: Literal["always", "sensitive", "never"] = "sensitive"
    enabled: bool = True


class AgentConfig(ResourceModel):
    name: str = Field(min_length=1, max_length=150)
    prompt: str = Field(min_length=1, max_length=50000)
    model_id: str = Field(min_length=1)
    knowledge_base_ids: list[str] = Field(default_factory=list)
    tool_ids: list[str] = Field(default_factory=list)
    enabled: bool = True


class Setting(ResourceModel):
    id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]+$", max_length=150)
    kind: Literal["model", "feishu", "integration"]
    name: str = Field(min_length=1, max_length=150)
    base_url: HttpUrl | None = None
    model: str = ""
    api_key: str = ""
    app_id: str = ""
    approval_code: str = ""
    applicant_user_id: str = ""
    form_field_id: str = ""
    app_secret: str = ""
    url: HttpUrl | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    secret: str = ""
    enabled: bool = False

    @field_validator("base_url", "url", mode="before")
    @classmethod
    def blank_url(cls, value):
        return value or None


class UserUpdate(ResourceModel):
    status: Literal["active", "disabled"] | None = None
    roles: list[Literal["user", "admin"]] | None = None
    reason: str = ""

    @field_validator("roles")
    @classmethod
    def nonempty_roles(cls, value):
        if value is not None and not value:
            raise ValueError("至少保留一个角色。")
        return value


class Search(ResourceModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=50)


class ToolTest(ResourceModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
