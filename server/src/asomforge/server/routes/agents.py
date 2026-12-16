# 提供可复用 Agent 配置的查询、创建、编辑和删除接口。
# @author tianjun
from fastapi import APIRouter

from asomforge.agent.contracts import AgentProfile, AgentProfileDraft
from asomforge.agent.service import AgentProfileService


def agent_router(service: AgentProfileService) -> APIRouter:
    """创建 Agent 配置路由。"""
    router = APIRouter(prefix="/api/agents", tags=["agents"])

    @router.get("", response_model=list[AgentProfile])
    def list_agents():
        """列出全部 Agent 配置。"""
        return service.list()

    @router.post("", response_model=AgentProfile, status_code=201)
    def create_agent(draft: AgentProfileDraft):
        """创建 Agent 配置。"""
        return service.create(draft)

    @router.get("/{agent_id}", response_model=AgentProfile)
    def get_agent(agent_id: str):
        """读取单个 Agent 配置。"""
        return service.get(agent_id)

    @router.put("/{agent_id}", response_model=AgentProfile)
    def update_agent(agent_id: str, draft: AgentProfileDraft):
        """校验 revision 后更新 Agent 配置。"""
        return service.update(agent_id, draft)

    @router.delete("/{agent_id}", status_code=204)
    async def delete_agent(agent_id: str):
        """删除没有被组织模板或独立对话引用的 Agent 配置。"""
        await service.delete(agent_id)

    return router
