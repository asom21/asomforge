# 编排 Workflow 的创建、更新、删除和引用资源校验。
# @author tianjun
from datetime import UTC, datetime
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.resources.contracts import Kind
from asomforge.configuration.resources.service import ConfigurationService
from asomforge.workflow.contracts import Workflow, WorkflowDraft
from asomforge.workflow.repository import WorkflowRepository


class WorkflowService:
    """处理 Workflow 生命周期并校验节点引用的配置资源。"""

    def __init__(self, repository: WorkflowRepository, configurations: ConfigurationService):
        """注入 Workflow 仓储和配置服务。"""
        self.repository = repository
        self.configurations = configurations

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
            workspace_path=draft.workspace_path.strip(),
            workspace_mode=draft.workspace_mode,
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
            workspace_path=draft.workspace_path.strip(),
            workspace_mode=draft.workspace_mode,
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

    def validate_resources(self, workflow: Workflow) -> None:
        """校验节点引用的 Skill 存在且启用。"""
        for node in workflow.nodes:
            for skill_id in node.skill_ids:
                self._require(skill_id, "skills", "Skill", node.name)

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
