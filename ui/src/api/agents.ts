// 调用可复用 Agent 配置的查询、创建、编辑和删除接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type AgentProfile = components['schemas']['AgentProfile'];
export type AgentProfileDraft = components['schemas']['AgentProfileDraft'];

const agentPath = (id?: string) => `/api/agents${id ? `/${id}` : ''}`;

export const agentsApi = {
  list: (signal?: AbortSignal) => request<AgentProfile[]>('/api/agents', { signal }),
  create: (draft: AgentProfileDraft) => request<AgentProfile>(agentPath(), jsonRequest(draft)),
  update: (id: string, draft: AgentProfileDraft) =>
    request<AgentProfile>(agentPath(id), jsonRequest(draft, 'PUT')),
  remove: (id: string) => request<void>(agentPath(id), { method: 'DELETE' }),
};
