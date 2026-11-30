# 定义配置资源类型、启用状态与各分类的运行时校验规则。
# @author tianjun
import re
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StrictBool,
    StrictStr,
    computed_field,
    model_validator,
)

from asomforge.configuration.checks.contracts import CheckResult
from asomforge.configuration.models.contracts import ModelConfig

Kind = Literal["skills", "mcp", "prompts", "models"]
KINDS: tuple[Kind, ...] = ("skills", "mcp", "prompts", "models")
VARIABLE = re.compile(r"{{\s*([A-Za-z_]\w*)\s*}}")


class ConfigModel(BaseModel):
    """配置契约基类，禁止未知字段。"""

    model_config = ConfigDict(extra="forbid")


def skill_manifest(content: str) -> dict:
    """解析 SKILL.md frontmatter 并校验名称与描述。"""
    match = re.match(r"\A---\s*\r?\n(.*?)\r?\n---(?:\s*\r?\n|$)", content, re.S)
    if not match:
        raise ValueError("SKILL.md 必须包含 YAML frontmatter")
    try:
        data = yaml.safe_load(match[1])
    except yaml.YAMLError as error:
        raise ValueError("SKILL.md 的 YAML 格式不正确") from error
    if not isinstance(data, dict):
        raise ValueError("Skill 清单必须是对象")
    name, description = data.get("name"), data.get("description")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        raise ValueError("Skill name 必须使用小写字母、数字和单个连字符")
    if len(name) > 64:
        raise ValueError("Skill name 最多 64 个字符")
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        raise ValueError("Skill description 必须为 1–1024 个字符的文本")
    return data


class SkillConfig(ConfigModel):
    """校验 Skill 正文并回填名称与描述。"""

    content: str
    skill_name: str = ""
    skill_description: str = ""

    @model_validator(mode="after")
    def validate_manifest(self) -> Self:
        """解析 frontmatter 并回填 Skill 元数据。"""
        manifest = skill_manifest(self.content)
        self.skill_name = manifest["name"]
        self.skill_description = manifest["description"]
        return self


class McpConfig(ConfigModel):
    """描述 stdio、HTTP 或 SSE 连接字段。"""

    type: Literal["stdio", "http", "sse"] = "stdio"
    command: StrictStr = ""
    args: list[StrictStr] = Field(default_factory=list)
    env: dict[str, StrictStr] = Field(default_factory=dict)
    cwd: str | None = None
    url: str = ""
    headers: dict[str, StrictStr] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def infer_transport(cls, data: dict) -> dict:
        """根据 command 或 url 推断传输类型。"""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        if data.get("command") and data.get("url"):
            raise ValueError("command 和 url 不能同时提供，请明确选择连接方式")
        if not data.get("type"):
            data["type"] = "http" if data.get("url") else "stdio"
        return data

    @model_validator(mode="after")
    def check_connection_fields(self) -> Self:
        """校验传输类型所需的连接字段。"""
        if self.type == "stdio" and not self.command.strip():
            raise ValueError("stdio 连接需要 command")
        if self.type != "stdio":
            if self.command:
                raise ValueError("HTTP/SSE 连接不使用 command")
            if not self.url.startswith(("http://", "https://")):
                raise ValueError("url 必须是 HTTP 或 HTTPS 地址")
            HttpUrl(self.url)
        return self


class PromptConfig(ConfigModel):
    """描述 Prompt 正文与变量。"""

    content: Annotated[str, Field(min_length=1)]
    variables: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_variables(self) -> Self:
        """从正文提取并去重双花括号变量。"""
        self.variables = list(dict.fromkeys(VARIABLE.findall(self.content)))
        return self


CONFIG_MODELS = {
    "skills": SkillConfig,
    "mcp": McpConfig,
    "prompts": PromptConfig,
    "models": ModelConfig,
}


class Draft(ConfigModel):
    """保存配置时提交的草稿。"""

    name: Annotated[str, Field(max_length=160)] = ""
    description: str = ""
    config: dict
    enabled: StrictBool | None = None
    revision: int | None = None
    clear_secrets: list[str] = Field(default_factory=list)


class EnabledChange(ConfigModel):
    """启用状态切换请求。"""

    enabled: StrictBool
    revision: Annotated[int, Field(ge=1)]


class Resource(ConfigModel):
    """保存到本机的配置资源。"""

    schema_version: Literal[1] = 1
    id: str
    kind: Kind
    name: str
    description: str = ""
    enabled: bool = True
    revision: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    config: dict
    secret_refs: dict[str, str] = Field(default_factory=dict)
    last_check: CheckResult | None = None
    model_checks: dict[str, CheckResult] = Field(default_factory=dict)

    @computed_field
    @property
    def secret_fields(self) -> list[str]:
        """返回已保存的私密字段名。"""
        return sorted(self.secret_refs)
