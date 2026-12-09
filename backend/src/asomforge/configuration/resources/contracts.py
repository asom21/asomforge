# 定义 Skill、Prompt 配置类型与运行时校验规则。
# @author tianjun
import re
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

Kind = Literal["skills", "prompts"]
KINDS: tuple[Kind, ...] = ("skills", "prompts")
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
    "prompts": PromptConfig,
}


class Draft(ConfigModel):
    """保存配置时提交的草稿。"""

    name: Annotated[str, Field(max_length=160)] = ""
    description: str = ""
    config: dict
    enabled: StrictBool | None = None
    revision: int | None = None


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
