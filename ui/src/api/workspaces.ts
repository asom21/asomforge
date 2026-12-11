// 调用工作区查询、创建、编辑和删除接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type Workspace = components['schemas']['Workspace'];
export type WorkspaceDraft = components['schemas']['WorkspaceDraft'];

const workspacePath = (id?: string) => `/api/workspaces${id ? `/${id}` : ''}`;

export const workspacesApi = {
  list: (signal?: AbortSignal) => request<Workspace[]>('/api/workspaces', { signal }),
  create: (draft: WorkspaceDraft) => request<Workspace>(workspacePath(), jsonRequest(draft)),
  update: (id: string, draft: WorkspaceDraft) =>
    request<Workspace>(workspacePath(id), jsonRequest(draft, 'PUT')),
  remove: (id: string) => request<void>(workspacePath(id), { method: 'DELETE' }),
};
