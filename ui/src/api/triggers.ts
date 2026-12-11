// 调用项目定时触发的查询、创建、编辑和删除接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type Trigger = components['schemas']['Trigger'];
export type TriggerDraft = components['schemas']['TriggerDraft'];

const triggerPath = (id?: string) => `/api/triggers${id ? `/${id}` : ''}`;

export const triggersApi = {
  list: (workspaceId?: string, signal?: AbortSignal) =>
    request<Trigger[]>(
      `/api/triggers${workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : ''}`,
      { signal },
    ),
  create: (draft: TriggerDraft) => request<Trigger>(triggerPath(), jsonRequest(draft)),
  update: (id: string, draft: TriggerDraft) =>
    request<Trigger>(triggerPath(id), jsonRequest(draft, 'PUT')),
  remove: (id: string) => request<void>(triggerPath(id), { method: 'DELETE' }),
};
