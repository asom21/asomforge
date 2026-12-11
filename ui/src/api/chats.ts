// 调用独立对话的创建、消息发送、回答、取消和删除接口。
import { jsonRequest, request } from './client';
import type { components } from './schema';

export type Conversation = components['schemas']['Conversation'];
export type ChatDetail = components['schemas']['ChatDetail'];
export type ChatMessage = components['schemas']['ChatMessage'];
export type ChatRequest = components['schemas']['ChatRequest'];
export type ChatTurn = components['schemas']['ChatTurn'];
export type AnswerRequest = components['schemas']['AnswerRequest'];

type ChatCreate = components['schemas']['ChatCreate'];

const chatPath = (id?: string) => `/api/chats${id ? `/${id}` : ''}`;

export const chatsApi = {
  list: (workspaceId?: string, signal?: AbortSignal) => {
    const query = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : '';
    return request<Conversation[]>(`/api/chats${query}`, { signal });
  },
  create: (draft: ChatCreate) => request<Conversation>(chatPath(), jsonRequest(draft)),
  detail: (id: string, signal?: AbortSignal) => request<ChatDetail>(chatPath(id), { signal }),
  send: (id: string, text: string) =>
    request<ChatTurn>(`${chatPath(id)}/messages`, jsonRequest({ text })),
  answer: (id: string, answer: AnswerRequest) =>
    request<ChatRequest>(`${chatPath(id)}/answer`, jsonRequest(answer)),
  cancel: (id: string) => request<void>(`${chatPath(id)}/cancel`, { method: 'POST' }),
  remove: (id: string) => request<void>(chatPath(id), { method: 'DELETE' }),
};
