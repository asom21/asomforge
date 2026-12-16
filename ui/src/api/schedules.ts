// 调用定时任务的查询、创建、编辑和删除接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type ScheduledTask = components['schemas']['ScheduledTask'];
export type ScheduledTaskDraft = components['schemas']['ScheduledTaskDraft'];

const path = (id?: string) => `/api/schedules${id ? `/${id}` : ''}`;

export const schedulesApi = {
  list: (workspaceId?: string, signal?: AbortSignal) => {
    const query = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : '';
    return request<ScheduledTask[]>(`/api/schedules${query}`, { signal });
  },
  create: (draft: ScheduledTaskDraft) => request<ScheduledTask>(path(), jsonRequest(draft)),
  update: (id: string, draft: ScheduledTaskDraft) =>
    request<ScheduledTask>(path(id), jsonRequest(draft, 'PUT')),
  remove: (id: string) => request<void>(path(id), { method: 'DELETE' }),
};
