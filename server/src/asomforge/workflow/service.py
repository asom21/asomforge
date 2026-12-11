# 编排 Workflow 的创建、更新、删除和引用资源校验。
# @author tianjun
from datetime import UTC, datetime
from uuid import uuid4

from asomforge.agent.service import AgentProfileService
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.contracts import Kind
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.workflow.contracts import Workflow, WorkflowDraft
from asomforge.workflow.repository import WorkflowRepository


class WorkflowService:
    """处理 Workflow 生命周期并校验节点引用的配置资源。"""

    def __init__(
        self,
        repository: WorkflowRepository,
        configurations: ConfigurationService,
        agents: AgentProfileService,
    ):
        """注入 Workflow 仓储、配置服务和 Agent 配置服务。"""
        self.repository = repository
        self.configurations = configurations
        self.agents = agents

    def list(self) -> list[Workflow]:
        """返回全部 Workflow。"""
        return self.repository.list()

    def get(self, workflow_id: str) -> Workflow:
        """按 ID 读取 Workflow。"""
        return self.repository.get(workflow_id)

    def create(self, draft: WorkflowDraft) -> Workflow:
        """创建并保存新的 Workflow。"""
        now = datetime.now(UTC)
        workflow = Workflow(
            id=str(uuid4()),
            name=draft.name,
            description=draft.description,
            nodes=draft.nodes,
            edges=draft.edges,
            revision=1,
            created_at=now,
            updated_at=now,
        )
        self.validate_resources(workflow)
        return self.repository.save(workflow)

    def update(self, workflow_id: str, draft: WorkflowDraft) -> Workflow:
        """校验 revision 后更新 Workflow。"""
        current = self.repository.get(workflow_id)
        if draft.revision != current.revision:
            raise ConfigurationError("Workflow 已被修改，请刷新后再保存", 409)
        workflow = Workflow(
            id=current.id,
            name=draft.name,
            description=draft.description,
            workspace_path=current.workspace_path,
            workspace_mode=current.workspace_mode,
            nodes=draft.nodes,
            edges=draft.edges,
            revision=current.revision + 1,
            created_at=current.created_at,
            updated_at=datetime.now(UTC),
        )
        self.validate_resources(workflow)
        return self.repository.save(workflow)

    def delete(self, workflow_id: str) -> None:
        """删除 Workflow。"""
        self.repository.delete(workflow_id)

    def resolve_agents(self, workflow: Workflow) -> Workflow:
        """把节点引用的 Agent 配置展开为本次运行的固定节点配置。"""
        nodes = []
        for node in workflow.nodes:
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
                        "skill_ids": profile.skill_ids,
                        "permission_mode": profile.permission_mode,
                        "allow_questions": profile.allow_questions,
                    }
                )
            )
        return workflow.model_copy(update={"nodes": nodes})

    def validate_resources(self, workflow: Workflow, require_profiles: bool = True) -> None:
        """校验节点引用的 Agent 配置和 Skill 存在且可用。"""
        for node in workflow.nodes:
            if node.profile_id and require_profiles:
                profile = self.agents.get(node.profile_id)
                self.agents.validate_resources(profile)
                continue
            for skill_id in node.skill_ids:
                self._require(skill_id, "skills", "Skill", node.name)

    async def is_agent_referenced(self, agent_id: str) -> bool:
        """判断是否有流程模板节点引用该 Agent 配置。"""
        return any(
            node.profile_id == agent_id
            for workflow in self.repository.list()
            for node in workflow.nodes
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
