// 展示 CLI 会话的提问或权限请求，提交回答后继续同一会话。
import { useState, type FormEvent } from 'react';
import { CircleAlert, History, Send, ShieldQuestion, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { runsApi, type RunDetail } from '../../api/workflows';
import { Modal } from '../../components/Modal';
import { MessageBubble } from './MessageBubble';

export function AnswerDialog({
  detail,
  onClose,
  onAnswered,
  onOpenHistory,
}: {
  detail: RunDetail;
  onClose: () => void;
  onAnswered: () => Promise<void>;
  onOpenHistory: (nodeRunId: string) => void;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [answer, setAnswer] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const request = detail.pending_request;
  if (!request) return null;
  const requestId = request.request_id;
  const allowCustom = request.allow_custom;
  const options = request.options ?? [];
  const node = detail.nodes.find((item) => item.id === request.node_run_id);
  const recent = detail.messages
    .filter((message) => message.node_run_id === request.node_run_id)
    .slice(-4);
  const permission = request.kind === 'permission';
  const canSubmit = permission
    ? selected.length > 0
    : selected.length > 0 || (request.allow_custom && answer.trim().length > 0);

  function pick(option: { id: string; label: string; description?: string }) {
    setSelected((current) => {
      if (request?.multiple) {
        return current.includes(option.id)
          ? current.filter((value) => value !== option.id)
          : [...current, option.id];
      }
      return [option.id];
    });
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit) return;
    setBusy(true);
    setError('');
    try {
      if (permission) {
        await runsApi.answer(detail.run.id, {
          request_id: requestId,
          text: '',
          action: selected[0] as 'allow' | 'deny' | 'allow_for_session',
        });
      } else {
        const labels = options
          .filter((option) => selected.includes(option.id))
          .map((option) => option.label);
        await runsApi.answer(detail.run.id, {
          request_id: requestId,
          answers: labels,
          text: allowCustom ? answer.trim() : '',
        });
      }
      await onAnswered();
      onClose();
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  return (
    <Modal
      onClose={onClose}
      label={permission ? '处理权限请求' : '回答 Agent 提问'}
      className="workspace-dialog answer-dialog"
    >
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div className="answer-title">
            <span className="alert-mark" aria-hidden="true">
              !
            </span>
            <div>
              <p className="muted">
                {node?.name ?? 'Agent'} / {permission ? '等待授权' : '等待回答'}
              </p>
              <h2>{permission ? 'CLI 请求使用工具' : 'Agent 需要补充信息'}</h2>
            </div>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body answer-body">
          <div className="answer-question">
            {permission ? <ShieldQuestion size={17} /> : <CircleAlert size={17} />}
            <p>{request.prompt}</p>
          </div>
          {!!options.length && (
            <div className="answer-options" role="group" aria-label="可选项">
              {options.map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={`answer-option ${selected.includes(option.id) ? 'selected' : ''}`}
                  onClick={() => pick(option)}
                >
                  <strong>{option.label}</strong>
                  {option.description && <small>{option.description}</small>}
                </button>
              ))}
            </div>
          )}
          {!!recent.length && (
            <details className="answer-context">
              <summary>查看最近上下文</summary>
              <div className="message-list compact">
                {recent.map((message) => (
                  <MessageBubble key={message.id} message={message} />
                ))}
              </div>
            </details>
          )}
          {!permission && request.allow_custom && (
            <label className="wf-field">
              <span>补充回答</span>
              <textarea
                rows={4}
                autoFocus
                value={answer}
                onChange={(event) => setAnswer(event.target.value)}
                placeholder="也可以直接输入自定义回答"
              />
            </label>
          )}
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">提交后 CLI 会话继续执行</span>
          <div>
            <button
              type="button"
              className="text-button"
              onClick={() => onOpenHistory(request.node_run_id)}
            >
              <History size={14} />
              历史记录
            </button>
            <button type="button" onClick={onClose} disabled={busy}>
              取消
            </button>
            <button type="submit" className="primary" disabled={busy || !canSubmit}>
              <Send size={15} />
              {busy ? '提交中…' : permission ? '提交授权' : '提交回答'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
