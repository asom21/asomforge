# 管理 Agent 配置生命周期并校验其引用的 Skill。
# @author tianjun
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

from asomforge.agent.contracts import AgentProfile, AgentProfileDraft
from asomforge.agent.repository import AgentRepository
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService


class AgentProfileService:
    """处理 Agent 配置的创建、更新、删除和资源校验。"""

    def __init__(self, repository: AgentRepository, configurations: ConfigurationService):
        """注入 Agent 仓储和配置服务。"""
        self.repository = repository
        self.configurations = configurations
        self.references: list[Callable[[str], Awaitable[bool]]] = []

    def bind_references(self, *references: Callable[[str], Awaitable[bool]]) -> None:
        """注入判断 Agent 是否被流程模板或聊天线程引用的回调。"""
        self.references = list(references)

    def list(self) -> list[AgentProfile]:
        """返回全部 Agent 配置。"""
        return self.repository.list()

    def get(self, agent_id: str) -> AgentProfile:
        """按 ID 读取 Agent 配置。"""
        return self.repository.get(agent_id)

    def create(self, draft: AgentProfileDraft) -> AgentProfile:
        """校验引用的 Skill 后创建 Agent 配置。"""
        now = datetime.now(UTC)
        profile = AgentProfile(
            id=str(uuid4()),
            name=draft.name.strip(),
            description=draft.description,
            platform=draft.platform,
            prompt=draft.prompt,
            model=draft.model.strip(),
            skill_ids=draft.skill_ids,
            permission_mode=draft.permission_mode,
            allow_questions=draft.allow_questions,
            created_at=now,
            updated_at=now,
        )
        self.validate_resources(profile)
        return self.repository.save(profile)

    def update(self, agent_id: str, draft: AgentProfileDraft) -> AgentProfile:
        """校验 revision 和 Skill 后更新 Agent 配置。"""
        current = self.repository.get(agent_id)
        if draft.revision != current.revision:
            raise ConfigurationError("Agent 配置已被修改，请刷新后再保存", 409)
        profile = current.model_copy(
            update={
                "name": draft.name.strip(),
                "description": draft.description,
                "platform": draft.platform,
                "prompt": draft.prompt,
                "model": draft.model.strip(),
                "skill_ids": draft.skill_ids,
                "permission_mode": draft.permission_mode,
                "allow_questions": draft.allow_questions,
                "revision": current.revision + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        self.validate_resources(profile)
        return self.repository.save(profile)

    async def delete(self, agent_id: str) -> None:
        """删除未被流程模板或聊天线程引用的 Agent 配置。"""
        for check in self.references:
            if await check(agent_id):
                raise ConfigurationError("Agent 配置仍被流程或对话引用，不能删除", 409)
        self.repository.delete(agent_id)

    def validate_resources(self, profile: AgentProfile) -> None:
        """确认 Agent 配置引用的 Skill 存在且启用。"""
        for skill_id in profile.skill_ids:
            try:
                resource = self.configurations.repository.get("skills", skill_id)
            except ConfigurationError as error:
                if error.status == 404:
                    raise ConfigurationError(
                        f"Agent 配置“{profile.name}”引用的 Skill 不存在"
                    ) from error
                raise
            if not resource.enabled:
                raise ConfigurationError(f"Agent 配置“{profile.name}”引用的 Skill 已停用")
