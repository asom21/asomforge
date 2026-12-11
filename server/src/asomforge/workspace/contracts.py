# 定义工作区登记信息与创建、编辑请求契约。
# @author tianjun
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_WORKSPACE_ID = "default"
WorkspaceKind = Literal["scratch", "project"]
WorkspaceMode = Literal["worktree", "shared"]


class WorkspaceContract(BaseModel):
    """工作区模块的严格 Pydantic 基类。"""

    model_config = ConfigDict(extra="forbid")


class Workspace(WorkspaceContract):
    """一个默认或项目工作区的登记信息。"""

    schema_version: Literal[1] = 1
    id: str
    name: Annotated[str, Field(min_length=1, max_length=120)]
    kind: WorkspaceKind = "project"
    root_path: str
    mode: WorkspaceMode = "worktree"
    revision: Annotated[int, Field(ge=1)] = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WorkspaceDraft(WorkspaceContract):
    """创建或编辑工作区时提交的草稿。"""

    name: Annotated[str, Field(min_length=1, max_length=120)]
    root_path: str
    mode: WorkspaceMode = "worktree"
    revision: int | None = None

    @model_validator(mode="after")
    def require_root_path(self) -> Self:
        """拒绝空白目录路径。"""
        if not self.root_path.strip():
            raise ValueError("请填写工作区目录")
        return self
