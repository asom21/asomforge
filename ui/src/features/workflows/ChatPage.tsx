// 在工作区中与一个 Agent 配置持续对话，并处理运行时提问与授权。
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, Bot, CircleAlert, Send, ShieldQuestion, Square, Trash2 } from 'lucide-react';
import {
  chatsApi,
  type AnswerRequest,
  type ChatDetail,
  type ChatRequest,
  type Conversation,
} from '../../api/chats';
import { errorMessage } from '../../api/client';
import { MessageBubble } from '../runs/MessageBubble';
import { statusLabel } from '../runs/status';

const ACTIVE_STATUSES = ['running', 'waiting_input'];

export function ChatPage({
  conversation,
  workspaceName,
  onBack,
  onDeleted,
}: {
  conversation: Conversation;
  workspaceName?: string;
  onBack: () => void;
  onDeleted: () => void;
}) {
  const [detail, setDetail] = useState<ChatDetail | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const next = await chatsApi.detail(conversation.id, signal);
        setDetail(next);
        setError('');
        return next;
      } catch (reason) {
        if (!signal?.aborted) setError(errorMessage(reason));
        return null;
      }
    },
    [conversation.id],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const turns = detail?.turns ?? [];
  const status = turns.at(-1)?.status ?? '';
  const active = ACTIVE_STATUSES.includes(status);
  const pending = detail?.pending_request ?? null;

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void load(), 900);
    return () => window.clearInterval(timer);
  }, [active, load]);

  useEffect(() => {
    textareaRef.current?.focus();
  }, [conversation.id, pending?.id, status]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const content = text.trim();
    if (!content || active) return;
    setBusy(true);
    setError('');
    try {
      await chatsApi.send(conversation.id, content);
      setText('');
      await load();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function answer(payload: AnswerRequest) {
    setBusy(true);
    setError('');
    try {
      await chatsApi.answer(conversation.id, payload);
      await load();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    setBusy(true);
    setError('');
    try {
      await chatsApi.cancel(conversation.id);
      await load();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!window.confirm(`删除对话“${conversation.title}”？消息记录将一并删除。`)) return;
    setBusy(true);
    setError('');
    try {
      await chatsApi.remove(conversation.id);
      onDeleted();
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  const messages = detail?.messages ?? [];
  const lastTurn = turns.at(-1);

  return (
    <div className="flow-page chat-page">
      <header className="flow-header">
        <button className="icon-button" aria-label="返回项目" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="flow-heading">
          <h1 className="flow-title">{detail?.conversation.title ?? conversation.title}</h1>
          <span className="flow-subtitle">
            <Bot size={13} /> {conversation.agent_name || 'Agent'} · 独立对话
            {workspaceName ? ` · ${workspaceName}` : ''}
            {status ? ` · ${statusLabel(status)}` : ''}
          </span>
        </div>
        <div className="flow-actions">
          {active && (
            <button type="button" onClick={() => void cancel()} disabled={busy}>
              <Square size={14} />
              停止
            </button>
          )}
          <button
            type="button"
            className="icon-button danger-icon"
            aria-label="删除对话"
            title="删除对话"
            disabled={busy || active}
            onClick={() => void remove()}
          >
            <Trash2 size={16} />
          </button>
        </div>
      </header>
      {error && (
        <div className="flow-banner error" role="alert">
          {error}
        </div>
      )}
      {lastTurn?.status === 'failed' && lastTurn.error && (
        <div className="flow-banner error" role="alert">
          上一轮执行失败：{lastTurn.error}
        </div>
      )}
      <div className="chat-body">
        <section className="chat-thread" aria-label="对话消息">
          {messages.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))}
          {!messages.length && !detail && <p className="muted">正在读取对话…</p>}
          {!messages.length && detail && (
            <div className="panel-empty">
              <p>这是一段新的对话。</p>
              <small>输入消息后，Agent 会在当前工作区目录中执行并持续保留线程。</small>
            </div>
          )}
          {status === 'running' && (
            <div className="chat-typing" role="status">
              Agent 正在执行…
            </div>
          )}
        </section>
        {pending && (
          <RequestPanel
            key={pending.id}
            request={pending}
            busy={busy}
            onAnswer={(payload) => void answer(payload)}
          />
        )}
        <form className="chat-composer" onSubmit={(event) => void send(event)}>
          <textarea
            ref={textareaRef}
            rows={3}
            value={text}
            disabled={active || !!pending || busy}
            placeholder={
              active
                ? 'Agent 正在执行，完成或停止后可以继续发送'
                : pending
                  ? '请先回答上方的问题或授权请求'
                  : '给 Agent 发送消息'
            }
            onChange={(event) => setText(event.target.value)}
          />
          <div className="chat-composer-actions">
            <small>对话直接在当前工作区目录执行，线程持久保存。</small>
            <button
              type="submit"
              className="primary"
              disabled={busy || active || !!pending || !text.trim()}
            >
              <Send size={15} />
              发送
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function RequestPanel({
  request,
  busy,
  onAnswer,
}: {
  request: ChatRequest;
  busy: boolean;
  onAnswer: (payload: AnswerRequest) => void;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [text, setText] = useState('');
  const options = request.options ?? [];
  const permission = request.kind === 'permission';
  const canSubmit = permission
    ? selected.length > 0
    : selected.length > 0 || (request.allow_custom && text.trim().length > 0);

  function pick(optionId: string) {
    setSelected((current) => {
      if (request.multiple) {
        return current.includes(optionId)
          ? current.filter((value) => value !== optionId)
          : [...current, optionId];
      }
      return [optionId];
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) return;
    if (permission) {
      onAnswer({
        request_id: request.request_id,
        text: '',
        action: selected[0] as AnswerRequest['action'],
      });
      return;
    }
    const labels = options
      .filter((option) => selected.includes(option.id))
      .map((option) => option.label);
    onAnswer({
      request_id: request.request_id,
      answers: labels,
      text: request.allow_custom ? text.trim() : '',
    });
  }

  return (
    <form className="chat-request" onSubmit={submit} aria-label="待处理请求">
      <div className="chat-request-heading">
        {permission ? <ShieldQuestion size={17} /> : <CircleAlert size={17} />}
        <div>
          <strong>{permission ? 'Agent 请求使用工具' : 'Agent 需要补充信息'}</strong>
          <p>{request.prompt}</p>
        </div>
      </div>
      {!!options.length && (
        <div className="answer-options" role="group" aria-label="可选项">
          {options.map((option) => (
            <button
              key={option.id}
              type="button"
              className={`answer-option ${selected.includes(option.id) ? 'selected' : ''}`}
              onClick={() => pick(option.id)}
            >
              <strong>{option.label}</strong>
              {option.description && <small>{option.description}</small>}
            </button>
          ))}
        </div>
      )}
      {!permission && request.allow_custom && (
        <textarea
          rows={2}
          value={text}
          placeholder="也可以直接输入自定义回答"
          onChange={(event) => setText(event.target.value)}
        />
      )}
      <div className="chat-request-actions">
        <span className="muted">提交后会话继续执行</span>
        <button type="submit" className="primary" disabled={busy || !canSubmit}>
          {busy ? '提交中…' : permission ? '提交授权' : '提交回答'}
        </button>
      </div>
    </form>
  );
}
