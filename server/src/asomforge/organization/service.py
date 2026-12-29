# 管理组织模板与工作区组织实例的创建、校验和 worktree 生命周期。
# @author tianjun
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from asomforge.agent.contracts import AgentCard, AgentProfile
from asomforge.agent.service import AgentProfileService
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.contracts import Kind
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.organization.contracts import (
    ORGANIZATION_PLATFORM,
    AgentNode,
    InstanceDraft,
    Organization,
    OrganizationDraft,
    OrganizationInstance,
)
from asomforge.organization.repository import InstanceRepository, OrganizationRepository
from asomforge.runner.workspace import (
    is_git_repository,
    prepare_instance_workspace,
    remove_instance_workspace,
    worktree_is_dirty,
)
from asomforge.workspace.service import WorkspaceService


class OrganizationService:
    """处理组织模板生命周期、资源校验和名片解析。"""

    def __init__(
        self,
        repository: OrganizationRepository,
        configurations: ConfigurationService,
        agents: AgentProfileService,
    ):
        """注入组织仓储、配置服务和 Agent 配置服务。"""
        self.repository = repository
        self.configurations = configurations
        self.agents = agents

    def list(self) -> list[Organization]:
        """返回全部组织模板。"""
        return self.repository.list()

    def get(self, organization_id: str) -> Organization:
        """按 ID 读取组织模板。"""
        return self.repository.get(organization_id)

    def create(self, draft: OrganizationDraft) -> Organization:
        """创建并保存新的组织模板。"""
        now = datetime.now(UTC)
        organization = Organization(
            id=str(uuid4()),
            name=draft.name,
            description=draft.description,
            nodes=draft.nodes,
            edges=draft.edges,
            revision=1,
            created_at=now,
            updated_at=now,
        )
        self.validate_resources(organization)
        return self.repository.save(organization)

    def update(self, organization_id: str, draft: OrganizationDraft) -> Organization:
        """校验 revision 后更新组织模板。"""
        current = self.repository.get(organization_id)
        if draft.revision != current.revision:
            raise ConfigurationError("组织已被修改，请刷新后再保存", 409)
        organization = Organization(
            id=current.id,
            name=draft.name,
            description=draft.description,
            nodes=draft.nodes,
            edges=draft.edges,
            revision=current.revision + 1,
            created_at=current.created_at,
            updated_at=datetime.now(UTC),
        )
        self.validate_resources(organization)
        return self.repository.save(organization)

    def delete(self, organization_id: str) -> None:
        """删除组织模板。"""
        self.repository.delete(organization_id)

    def resolve_agents(self, organization: Organization) -> Organization:
        """把节点引用的 Agent 配置展开为本次运行的固定节点配置。"""
        nodes = []
        for node in organization.nodes:
            if not node.profile_id:
                nodes.append(node)
                continue
            profile = self.agents.get(node.profile_id)
            nodes.append(
                node.model_copy(
                    update={
                        "platform": profile.platform,
                        "prompt": profile.prompt,
                        "model": profile.model,
                        "skill_ids": list(profile.skill_ids),
                        "permission_mode": profile.permission_mode,
                        "allow_questions": profile.allow_questions,
                    }
                )
            )
        return organization.model_copy(update={"nodes": nodes})

    def validate_resources(self, organization: Organization, require_profiles: bool = True) -> None:
        """校验节点引用、Skill 可用性，并确认第一版组织只使用 Claude。"""
        for node in organization.nodes:
            if node.profile_id and require_profiles:
                profile = self.agents.get(node.profile_id)
                if profile.platform != ORGANIZATION_PLATFORM:
                    raise ConfigurationError(
                        f"节点“{node.name}”引用的 Agent 不是 Claude 平台，组织第一版只支持 Claude"
                    )
                self.agents.validate_resources(profile)
                continue
            if node.platform != ORGANIZATION_PLATFORM:
                raise ConfigurationError(f"节点“{node.name}”必须使用 Claude 平台")
            for skill_id in node.skill_ids:
                self._require(skill_id, "skills", "Skill", node.name)

    def card_for(self, organization: Organization, node_id: str) -> AgentCard:
        """返回组织内某个节点的名片。"""
        node = organization.node(node_id)
        if node is None:
            return AgentCard()
        if node.profile_id:
            return self.agents.get(node.profile_id).card
        return self._inline_card(node)

    def _inline_card(self, node: AgentNode) -> AgentCard:
        """为内联节点生成与 Agent 配置一致的名片。"""
        profile = AgentProfile(
            id=node.id,
            name=node.name,
            description="",
            platform=node.platform,
            prompt=node.prompt or node.name,
            skill_ids=node.skill_ids,
        )
        card = self.agents.build_card(profile)
        return card.model_copy(update={"role": node.name})

    async def is_agent_referenced(self, agent_id: str) -> bool:
        """判断是否有组织模板节点引用该 Agent 配置。"""
        return any(
            node.profile_id == agent_id
            for organization in self.repository.list()
            for node in organization.nodes
        )

    def _require(self, resource_id: str, kind: Kind, label: str, node_name: str) -> None:
        """读取一个引用资源并检查启用状态。"""
        try:
            resource = self.configurations.repository.get(kind, resource_id)
        except ConfigurationError as error:
            if error.status == 404:
                raise ConfigurationError(f"节点“{node_name}”引用的{label}不存在") from error
            raise
        if not resource.enabled:
            raise ConfigurationError(f"节点“{node_name}”引用的{label}已停用")


class InstanceService:
    """管理工作区里的组织实例、固定版本和独占 worktree。"""

    def __init__(
        self,
        repository: InstanceRepository,
        organizations: OrganizationService,
        workspaces: WorkspaceService,
        data_root: Path,
    ):
        """注入实例仓储、组织服务、工作区服务和数据根目录。"""
        self.repository = repository
        self.organizations = organizations
        self.workspaces = workspaces
        self.data_root = data_root
        self.busy_check: Callable[[str], Awaitable[bool]] | None = None
        self.cleanup: Callable[[str], Awaitable[None]] | None = None
        self.schedule_check: Callable[[str], bool] | None = None

    def bind_runtime(
        self,
        busy_check: Callable[[str], Awaitable[bool]],
        cleanup: Callable[[str], Awaitable[None]],
        schedule_check: Callable[[str], bool] | None = None,
    ) -> None:
        """注入活动运行检查、定时任务检查和实例清理回调。"""
        self.busy_check = busy_check
        self.cleanup = cleanup
        self.schedule_check = schedule_check

    def list(self, workspace_id: str | None = None) -> list[OrganizationInstance]:
        """按工作区列出组织实例。"""
        return self.repository.list(workspace_id)

    def get(self, instance_id: str) -> OrganizationInstance:
        """按 ID 读取组织实例。"""
        return self.repository.get(instance_id)

    async def create(self, draft: InstanceDraft) -> OrganizationInstance:
        """在工作区安装组织模板并创建固定 worktree。"""
        organization = self.organizations.get(draft.organization_id)
        self.organizations.validate_resources(organization)
        workspace = self.workspaces.get(draft.workspace_id)
        name = draft.name.strip()
        if not name:
            raise ConfigurationError("请填写组织实例名称", 422)
        siblings = self.repository.list(workspace.id)
        if any(item.name == name for item in siblings):
            raise ConfigurationError("同一工作区已有同名组织实例", 409)
        is_git = await is_git_repository(Path(workspace.root_path))
        if not is_git and siblings:
            raise ConfigurationError("非 git 工作区只能安装一个组织实例", 409)
        instance_id = str(uuid4())
        prepared = await prepare_instance_workspace(
            self.data_root, instance_id, workspace.root_path
        )
        now = datetime.now(UTC)
        instance = OrganizationInstance(
            id=instance_id,
            name=name,
            organization_id=organization.id,
            organization_revision=organization.revision,
            workspace_id=workspace.id,
            worktree_path=str(prepared.path),
            worktree_branch=prepared.branch,
            worktree_kind=prepared.kind,
            organization_snapshot=organization,
            created_at=now,
            updated_at=now,
            resolved_at=now,
        )
        return self.repository.save(instance)

    async def upgrade(self, instance_id: str, revision: int) -> OrganizationInstance:
        """在实例空闲时把组织版本升级到指定 revision。"""
        instance = self.repository.get(instance_id)
        organization = self.organizations.get(instance.organization_id)
        if revision > organization.revision:
            raise ConfigurationError("目标组织版本不存在", 422)
        if revision == instance.organization_revision:
            return instance
        self.organizations.validate_resources(organization)
        if self.busy_check is not None and await self.busy_check(instance.id):
            raise ConfigurationError("组织实例正在执行任务，不能升级版本", 409)
        updated = instance.model_copy(
            update={
                "organization_revision": revision,
                "organization_snapshot": organization,
                "revision": instance.revision + 1,
                "resolved_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            }
        )
        return self.repository.save(updated)

    async def delete(self, instance_id: str, force: bool = False) -> None:
        """检查活动任务和 worktree 修改后删除组织实例。"""
        instance = self.repository.get(instance_id)
        if self.busy_check is not None and await self.busy_check(instance.id):
            raise ConfigurationError("组织实例正在执行任务，不能删除", 409)
        if self.schedule_check is not None and self.schedule_check(instance.id):
            raise ConfigurationError("组织实例仍有定时任务，不能删除", 409)
        workspace = self.workspaces.get(instance.workspace_id)
        if instance.worktree_kind == "worktree" and instance.worktree_path:
            path = Path(instance.worktree_path)
            if await worktree_is_dirty(path) and not force:
                raise ConfigurationError("工作树存在未提交修改，请确认后再删除", 409)
            await remove_instance_workspace(workspace.root_path, path)
        if self.cleanup is not None:
            await self.cleanup(instance.id)
        self.repository.delete(instance.id)

    def snapshot_for(self, instance: OrganizationInstance) -> Organization:
        """返回实例安装或升级时固定的组织定义快照。"""
        if instance.organization_snapshot is not None:
            return instance.organization_snapshot
        return self.organizations.get(instance.organization_id)

    def references_organization(self, organization_id: str) -> bool:
        """判断是否有组织实例引用该组织模板。"""
        return any(item.organization_id == organization_id for item in self.repository.list())

    def references_workspace(self, workspace_id: str) -> bool:
        """判断工作区是否安装了组织实例。"""
        return bool(self.repository.list(workspace_id))
