// 调用 Workflow、Run、运行时请求、产物和运行事件接口。
import { jsonRequest, request, responseError } from './client';
import type { components } from './schema';

export type Workflow = components['schemas']['Workflow'];
export type AgentNode = components['schemas']['AgentNode'];
export type Edge = components['schemas']['Edge'];
export type HandoffContract = components['schemas']['HandoffContract'];
export type Run = components['schemas']['Run'];
export type RunSummary = components['schemas']['RunSummary'];
export type RunDetail = components['schemas']['RunDetail'];
export type NodeRun = components['schemas']['NodeRun'];
export type Attempt = components['schemas']['Attempt'];
export type RuntimeRequest = components['schemas']['RuntimeRequest'];
export type AnswerRequest = components['schemas']['AnswerRequest'];
export interface RunEvent {
  seq: number;
  run_id: string;
  node_run_id?: string | null;
  type: string;
  payload: Record<string, unknown>;
  created_at?: string;
}
export type RunMessage = components['schemas']['Message'];
export type Artifact = components['schemas']['Artifact'];

type WorkflowDraft = components['schemas']['WorkflowDraft'];

const workflowPath = (id?: string) => `/api/workflows${id ? `/${id}` : ''}`;

export const workflowsApi = {
  list: (signal?: AbortSignal) => request<Workflow[]>('/api/workflows', { signal }),
  create: (draft: WorkflowDraft) => request<Workflow>(workflowPath(), jsonRequest(draft)),
  update: (id: string, draft: WorkflowDraft) =>
    request<Workflow>(workflowPath(id), jsonRequest(draft, 'PUT')),
  remove: (id: string) => request<void>(workflowPath(id), { method: 'DELETE' }),
};

export const runsApi = {
  list: (workflowId?: string, signal?: AbortSignal) =>
    request<RunSummary[]>(
      `/api/runs${workflowId ? `?workflow_id=${encodeURIComponent(workflowId)}` : ''}`,
      { signal },
    ),
  start: (workflowId: string, input: string, title?: string) =>
    request<Run>(`/api/workflows/${workflowId}/runs`, jsonRequest({ input, title })),
  detail: (runId: string, signal?: AbortSignal) =>
    request<RunDetail>(`/api/runs/${runId}`, { signal }),
  answer: (runId: string, answer: AnswerRequest) =>
    request<RuntimeRequest>(`/api/runs/${runId}/answer`, jsonRequest(answer)),
  resume: (runId: string) => request<void>(`/api/runs/${runId}/resume`, { method: 'POST' }),
  cancel: (runId: string) => request<void>(`/api/runs/${runId}/cancel`, { method: 'POST' }),
  retry: (runId: string, nodeRunId: string) =>
    request<void>(`/api/runs/${runId}/nodes/${nodeRunId}/retry`, { method: 'POST' }),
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
