// 调用收件箱接口，读取待回答、待确认和失败的运行事项。
import { request } from './client';
import type { components } from './schema';

export type InboxItem = components['schemas']['InboxItem'];

export const inboxApi = {
  list: (workspaceId?: string, signal?: AbortSignal) =>
    request<InboxItem[]>(
      `/api/inbox${workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : ''}`,
      { signal },
    ),
};
