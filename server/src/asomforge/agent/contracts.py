# 定义可复用 Agent 配置、自动名片及其创建、编辑请求契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

AgentPlatform = Literal["claude_code", "codex"]
PermissionMode = Literal["approval", "full_auto"]


class AgentContract(BaseModel):
    """Agent 配置模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class AgentCard(AgentContract):
    """从 Agent 配置自动生成的交接名片，供上游判断是否以及交给谁。"""

    role: str = ""
    summary: str = ""
    capabilities: list[str] = Field(default_factory=list)
    needs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    handoff_hint: str = ""


class AgentProfile(AgentContract):
    """可被流程节点和对话引用的 Agent 角色配置。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    platform: AgentPlatform = "codex"
    prompt: Annotated[str, Field(min_length=1)]
    model: str = ""
    skill_ids: list[str] = Field(default_factory=list)
    permission_mode: PermissionMode = "approval"
    allow_questions: bool = True
    card: AgentCard = Field(default_factory=AgentCard)
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def unique_skills(self) -> Self:
        """拒绝重复绑定的 Skill。"""
        if len(set(self.skill_ids)) != len(self.skill_ids):
            raise ValueError("同一 Agent 配置不能重复绑定 Skill")
        return self


class AgentProfileDraft(AgentContract):
    """创建或编辑 Agent 配置时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    platform: AgentPlatform = "codex"
    prompt: Annotated[str, Field(min_length=1)]
    model: str = ""
    skill_ids: list[str] = Field(default_factory=list)
    permission_mode: PermissionMode = "approval"
    allow_questions: bool = True
    revision: int | None = None
