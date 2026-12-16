# 以本地 JSON 文件保存组织模板和工作区组织实例。
# @author tianjun
import json
from pathlib import Path
from uuid import UUID

from asomforge.configuration.errors import ConfigurationError
from asomforge.infrastructure.files import atomic_json
from asomforge.organization.contracts import Organization, OrganizationInstance


class OrganizationRepository:
    """实现 doc/organizations 下的组织模板文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存组织模板目录。"""
        self.directory = root / "organizations"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, organization_id: str) -> Path:
        """校验组织 ID 并返回文件路径。"""
        try:
            UUID(organization_id)
        except ValueError as error:
            raise ConfigurationError("组织不存在", 404) from error
        return self.directory / f"{organization_id}.json"

    def list(self) -> list[Organization]:
        """按更新时间倒序列出全部组织模板。"""
        items = [self._read(path) for path in self.directory.glob("*.json") if path.is_file()]
        return sorted(items, key=lambda item: item.updated_at, reverse=True)

    def get(self, organization_id: str) -> Organization:
        """按 ID 读取组织模板。"""
        path = self._path(organization_id)
        if not path.is_file():
            raise ConfigurationError("组织不存在", 404)
        return self._read(path)

    def save(self, organization: Organization) -> Organization:
        """原子写入组织模板。"""
        atomic_json(self._path(organization.id), organization.model_dump(mode="json"))
        return organization

    def delete(self, organization_id: str) -> None:
        """删除组织模板文件。"""
        path = self._path(organization_id)
        if not path.is_file():
            raise ConfigurationError("组织不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> Organization:
        """读取并校验组织模板文件。"""
        try:
            return Organization.model_validate(json.loads(path.read_text("utf-8")))
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"组织文件不可读：{path.name}", 422) from error


class InstanceRepository:
    """实现 doc/instances 下的工作区组织实例文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存组织实例目录。"""
        self.directory = root / "instances"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, instance_id: str) -> Path:
        """校验实例 ID 并返回文件路径。"""
        try:
            UUID(instance_id)
        except ValueError as error:
            raise ConfigurationError("组织实例不存在", 404) from error
        return self.directory / f"{instance_id}.json"

    def list(self, workspace_id: str | None = None) -> list[OrganizationInstance]:
        """按工作区筛选并按更新时间倒序列出组织实例。"""
        items = [self._read(path) for path in self.directory.glob("*.json") if path.is_file()]
        if workspace_id:
            items = [item for item in items if item.workspace_id == workspace_id]
        return sorted(items, key=lambda item: item.updated_at, reverse=True)

    def get(self, instance_id: str) -> OrganizationInstance:
        """按 ID 读取组织实例。"""
        path = self._path(instance_id)
        if not path.is_file():
            raise ConfigurationError("组织实例不存在", 404)
        return self._read(path)

    def save(self, instance: OrganizationInstance) -> OrganizationInstance:
        """原子写入组织实例。"""
        atomic_json(self._path(instance.id), instance.model_dump(mode="json"))
        return instance

    def delete(self, instance_id: str) -> None:
        """删除组织实例文件。"""
        path = self._path(instance_id)
        if not path.is_file():
            raise ConfigurationError("组织实例不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> OrganizationInstance:
        """读取并校验组织实例文件。"""
        try:
            return OrganizationInstance.model_validate(json.loads(path.read_text("utf-8")))
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"组织实例文件不可读：{path.name}", 422) from error
