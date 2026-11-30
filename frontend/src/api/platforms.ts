// 调用 Codex 与 DeepSeek Harness 固定平台设置及试运行接口。
import { request, responseError } from './client';
import { readEventStream } from './events';
import type { components } from './schema';

export type PlatformId = components['schemas']['PlatformSettings']['platform'];
export type PlatformSettings = components['schemas']['PlatformSettings'];
export type PlatformSettingsUpdate = components['schemas']['PlatformSettingsUpdate'];
export type PlatformDetection = components['schemas']['PlatformDetection'];
export type PlatformCatalog = components['schemas']['PlatformCatalog'];
type PlatformTestResult = components['schemas']['PlatformTestResult'];
export type PlatformEvent = PlatformTestResult | components['schemas']['CheckRunningEvent'];

export const platformsApi = {
  list: () => request<PlatformCatalog>('/api/platforms'),
  detect: (platform: PlatformId, draft?: PlatformSettingsUpdate, signal?: AbortSignal) =>
    request<PlatformDetection>(`/api/platforms/${platform}/detect`, {
      method: 'POST',
      signal,
      ...(draft
        ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft) }
        : {}),
    }),
  save: (platform: PlatformId, settings: PlatformSettingsUpdate) =>
    request<PlatformSettings>(`/api/platforms/${platform}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings),
    }),
  async test(platform: PlatformId, signal: AbortSignal, onEvent: (event: PlatformEvent) => void) {
    const response = await fetch(`/api/platforms/${platform}/test`, { method: 'POST', signal });
    if (!response.ok) throw await responseError(response);
    await readEventStream(response, signal, onEvent, (event) => event.status !== 'running');
  },
};
