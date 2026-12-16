// 调用全局组织模板的增删改查接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type Organization = components['schemas']['Organization'];
export type OrganizationDraft = components['schemas']['OrganizationDraft'];
export type AgentNode = components['schemas']['AgentNode'];
export type Edge = components['schemas']['Edge'];
export type AgentCard = components['schemas']['AgentCard'];

const path = (id?: string) => `/api/organizations${id ? `/${id}` : ''}`;

export const organizationsApi = {
  list: (signal?: AbortSignal) => request<Organization[]>('/api/organizations', { signal }),
  create: (draft: OrganizationDraft) => request<Organization>(path(), jsonRequest(draft)),
  update: (id: string, draft: OrganizationDraft) =>
    request<Organization>(path(id), jsonRequest(draft, 'PUT')),
  remove: (id: string) => request<void>(path(id), { method: 'DELETE' }),
};
