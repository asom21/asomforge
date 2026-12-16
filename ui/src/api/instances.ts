// 调用工作区组织实例的查询、安装、升级和删除接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type OrganizationInstance = components['schemas']['OrganizationInstance'];
export type InstanceDraft = components['schemas']['InstanceDraft'];
export type InstanceUpgrade = components['schemas']['InstanceUpgrade'];

const path = (id?: string) => `/api/instances${id ? `/${id}` : ''}`;

export const instancesApi = {
  list: (workspaceId?: string, signal?: AbortSignal) => {
    const query = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : '';
    return request<OrganizationInstance[]>(`/api/instances${query}`, { signal });
  },
  create: (draft: InstanceDraft) => request<OrganizationInstance>(path(), jsonRequest(draft)),
  upgrade: (id: string, organizationRevision: number) =>
    request<OrganizationInstance>(
      `${path(id)}/upgrade`,
      jsonRequest({ organization_revision: organizationRevision } satisfies InstanceUpgrade),
    ),
  remove: (id: string, force = false) =>
    request<void>(`${path(id)}${force ? '?force=true' : ''}`, { method: 'DELETE' }),
};
