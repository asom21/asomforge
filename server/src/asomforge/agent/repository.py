# 以本地 JSON 文件保存可复用 Agent 配置。
# @author tianjun
import json
from pathlib import Path
from uuid import UUID

from asomforge.agent.contracts import AgentProfile
from asomforge.configuration.errors import ConfigurationError
from asomforge.infrastructure.files import atomic_json


class AgentRepository:
    """实现 doc/agents 下的 Agent 配置文件仓储。"""

    def __init__(self, root: Path):
        """创建并保存 Agent 配置目录。"""
        self.directory = root / "agents"
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, agent_id: str) -> Path:
        """校验 Agent 配置 ID 并返回文件路径。"""
        try:
            UUID(agent_id)
        except ValueError as error:
            raise ConfigurationError("Agent 配置不存在", 404) from error
        return self.directory / f"{agent_id}.json"

    def list(self) -> list[AgentProfile]:
        """按更新时间倒序列出全部 Agent 配置。"""
        agents = [self._read(path) for path in self.directory.glob("*.json") if path.is_file()]
        return sorted(agents, key=lambda item: item.updated_at, reverse=True)

    def get(self, agent_id: str) -> AgentProfile:
        """按 ID 读取 Agent 配置。"""
        path = self._path(agent_id)
        if not path.is_file():
            raise ConfigurationError("Agent 配置不存在", 404)
        return self._read(path)

    def save(self, agent: AgentProfile) -> AgentProfile:
        """原子写入 Agent 配置。"""
        atomic_json(self._path(agent.id), agent.model_dump(mode="json"))
        return agent

    def delete(self, agent_id: str) -> None:
        """删除 Agent 配置文件。"""
        path = self._path(agent_id)
        if not path.is_file():
            raise ConfigurationError("Agent 配置不存在", 404)
        path.unlink()

    def _read(self, path: Path) -> AgentProfile:
        """读取并校验单个 Agent 配置文件。"""
        try:
            return AgentProfile.model_validate(json.loads(path.read_text("utf-8")))
        except (ValueError, OSError) as error:
            raise ConfigurationError(f"Agent 配置文件不可读：{path.name}", 422) from error
