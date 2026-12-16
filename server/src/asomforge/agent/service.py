# 管理 Agent 配置生命周期、自动名片生成及 Skill 引用校验。
# @author tianjun
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

from asomforge.agent.contracts import AgentCard, AgentProfile, AgentProfileDraft
from asomforge.agent.repository import AgentRepository
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.service import ConfigurationService

NEEDS_PREFIXES = ("需要输入", "输入要求", "需要")
OUTPUT_PREFIXES = ("产出", "输出要求", "输出")


class AgentProfileService:
    """处理 Agent 配置的创建、更新、删除、资源校验和名片生成。"""

    def __init__(self, repository: AgentRepository, configurations: ConfigurationService):
        """注入 Agent 仓储和配置服务。"""
        self.repository = repository
        self.configurations = configurations
        self.references: list[Callable[[str], Awaitable[bool]]] = []

    def bind_references(self, *references: Callable[[str], Awaitable[bool]]) -> None:
        """注入判断 Agent 是否被组织模板或聊天线程引用的回调。"""
        self.references = list(references)

    def list(self) -> list[AgentProfile]:
        """返回全部 Agent 配置。"""
        return self.repository.list()

    def get(self, agent_id: str) -> AgentProfile:
        """按 ID 读取 Agent 配置。"""
        return self.repository.get(agent_id)

    def create(self, draft: AgentProfileDraft) -> AgentProfile:
        """校验引用的 Skill 后创建 Agent 配置并生成名片。"""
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
        profile = profile.model_copy(update={"card": self.build_card(profile)})
        return self.repository.save(profile)

    def update(self, agent_id: str, draft: AgentProfileDraft) -> AgentProfile:
        """校验 revision 和 Skill 后更新 Agent 配置并刷新名片。"""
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
        profile = profile.model_copy(update={"card": self.build_card(profile)})
        return self.repository.save(profile)

    async def delete(self, agent_id: str) -> None:
        """删除未被组织模板或聊天线程引用的 Agent 配置。"""
        for check in self.references:
            if await check(agent_id):
                raise ConfigurationError("Agent 配置仍被组织或对话引用，不能删除", 409)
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

    def build_card(self, profile: AgentProfile) -> AgentCard:
        """从 Agent 配置和 Skill 自动生成交接名片。"""
        lines = [line.strip() for line in profile.prompt.splitlines() if line.strip()]
        summary_source = profile.description.strip() or " ".join(lines)
        summary = summary_source[:240]
        capabilities = []
        for skill_id in profile.skill_ids:
            try:
                resource = self.configurations.repository.get("skills", skill_id)
            except ConfigurationError:
                continue
            skill_name = str(resource.config.get("skill_name") or resource.name)
            description = str(resource.config.get("skill_description") or "").strip()
            capabilities.append(f"{skill_name}：{description}" if description else skill_name)
        needs = self._collect_lines(lines, NEEDS_PREFIXES) or [
            "任务说明",
            "上游交接摘要与产物",
            "工作区内相关文件",
        ]
        outputs = self._collect_lines(lines, OUTPUT_PREFIXES) or [
            "任务结果说明",
            "工作区内的文件修改",
        ]
        hint = profile.description.strip() or f"当任务需要“{profile.name}”的职责能力时交给它"
        return AgentCard(
            role=profile.name,
            summary=summary,
            capabilities=capabilities,
            needs=needs,
            outputs=outputs,
            handoff_hint=hint[:240],
        )

    @staticmethod
    def _collect_lines(lines: list[str], prefixes: tuple[str, ...]) -> list[str]:
        """提取以指定关键词开头的提示词条目。"""
        found = []
        for line in lines:
            for prefix in prefixes:
                if line.startswith(prefix):
                    value = line[len(prefix) :].lstrip("：: ").strip()
                    if value:
                        found.append(value)
                    break
        return found
