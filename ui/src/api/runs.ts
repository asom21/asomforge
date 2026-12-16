// 调用 Run、成员线程、运行时请求、验收、交接上限、产物和事件接口。
import { jsonRequest, request, responseError } from './client';
import type { components } from './schema';

export type Run = components['schemas']['Run'];
export type RunCreate = components['schemas']['RunCreate'];
export type RunSummary = components['schemas']['RunSummary'];
export type RunDetail = components['schemas']['RunDetail'];
export type Conversation = components['schemas']['Conversation'];
export type ConversationDetail = components['schemas']['ConversationDetail'];
export type NodeRun = components['schemas']['NodeRun'];
export type Handoff = components['schemas']['Handoff'];
export type Attempt = components['schemas']['Attempt'];
export type RuntimeRequest = components['schemas']['RuntimeRequest'];
export type AnswerRequest = components['schemas']['AnswerRequest'];
export type ReviewRequest = components['schemas']['ReviewRequest'];
export type RunMessage = components['schemas']['Message'];
export type Artifact = components['schemas']['Artifact'];
export interface RunEvent {
  seq: number;
  run_id: string;
  node_run_id?: string | null;
  type: string;
  payload: Record<string, unknown>;
  created_at?: string;
}

export type RunFilters = { instanceId?: string; workspaceId?: string };

function queryString(filters: RunFilters): string {
  const params = new URLSearchParams();
  if (filters.instanceId) params.set('instance_id', filters.instanceId);
  if (filters.workspaceId) params.set('workspace_id', filters.workspaceId);
  const query = params.toString();
  return query ? `?${query}` : '';
}

export const runsApi = {
  list: (filters: RunFilters = {}, signal?: AbortSignal) =>
    request<RunSummary[]>(`/api/runs${queryString(filters)}`, { signal }),
  start: (instanceId: string, draft: RunCreate) =>
    request<Run>(`/api/instances/${instanceId}/runs`, jsonRequest(draft)),
  detail: (runId: string, signal?: AbortSignal) =>
    request<RunDetail>(`/api/runs/${runId}`, { signal }),
  listConversations: (filters: RunFilters = {}, signal?: AbortSignal) =>
    request<Conversation[]>(`/api/conversations${queryString(filters)}`, { signal }),
  conversation: (conversationId: string, signal?: AbortSignal) =>
    request<ConversationDetail>(`/api/conversations/${conversationId}`, { signal }),
  answer: (runId: string, answer: AnswerRequest) =>
    request<RuntimeRequest>(`/api/runs/${runId}/answer`, jsonRequest(answer)),
  resume: (runId: string) => request<void>(`/api/runs/${runId}/resume`, { method: 'POST' }),
  cancel: (runId: string) => request<void>(`/api/runs/${runId}/cancel`, { method: 'POST' }),
  retry: (runId: string, nodeRunId: string) =>
    request<void>(`/api/runs/${runId}/nodes/${nodeRunId}/retry`, { method: 'POST' }),
  review: (runId: string, nodeRunId: string, review: ReviewRequest) =>
    request<void>(`/api/runs/${runId}/nodes/${nodeRunId}/review`, jsonRequest(review)),
  resolveLimit: (runId: string, nodeRunId: string) =>
    request<void>(`/api/runs/${runId}/nodes/${nodeRunId}/limit`, { method: 'POST' }),
  async artifact(runId: string, artifactId: string): Promise<string> {
    const response = await fetch(`/api/runs/${runId}/artifacts/${artifactId}`);
    if (!response.ok) throw await responseError(response);
    return response.text();
  },
};

export async function streamRunEvents(
  runId: string,
  signal: AbortSignal,
  lastSeq: number,
  onEvent: (event: RunEvent) => void,
): Promise<number> {
  const response = await fetch(`/api/runs/${runId}/events`, {
    signal,
    headers: {
      Accept: 'text/event-stream',
      ...(lastSeq ? { 'Last-Event-ID': String(lastSeq) } : {}),
    },
  });
  if (!response.ok) throw await responseError(response);
  if (!response.body) throw new Error('服务没有返回运行事件流');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let current = lastSeq;
  const consume = (block: string) => {
    const data = block
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart());
    if (!data.length) return;
    const event = JSON.parse(data.join('\n')) as RunEvent;
    current = Math.max(current, event.seq);
    onEvent(event);
  };
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary = /\r?\n\r?\n/.exec(buffer);
      while (boundary) {
        consume(buffer.slice(0, boundary.index));
        buffer = buffer.slice(boundary.index + boundary[0].length);
        boundary = /\r?\n\r?\n/.exec(buffer);
      }
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
    return current;
  } finally {
    reader.releaseLock();
  }
}
