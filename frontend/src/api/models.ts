// 调用模型发现与草稿、已保存版本的真实文本测试接口。
import { request, responseError, type CheckResult } from './client';
import { readEventStream } from './events';
import type { ModelConnection, ModelEntry } from '../features/configuration/models/values';

export interface ModelSource {
  config: ModelConnection;
  resource_id?: string;
  revision?: number;
  clear_api_key?: boolean;
}
interface ProbeSelection {
  model_id: string;
  reasoning_effort?: string;
}

export async function discoverModels(
  source: ModelSource,
  signal: AbortSignal,
): Promise<ModelEntry[]> {
  const result = await request<{ models: ModelEntry[] }>('/api/model-connections/discover', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(source),
    signal,
  });
  return result.models;
}

export async function testModel(
  source: ModelSource | { resource_id: string; revision: number },
  selection: ProbeSelection,
  signal: AbortSignal,
  onEvent: (value: CheckResult) => void,
): Promise<void> {
  const draft = 'config' in source;
  const url = draft
    ? '/api/model-connections/test'
    : `/api/configurations/models/${source.resource_id}/test`;
  const body = draft ? { ...source, ...selection } : { revision: source.revision, ...selection };
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok) throw await responseError(response);
  await readEventStream(response, signal, onEvent, (event) => event.status !== 'running');
}
