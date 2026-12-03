// 展示当前待回答提问，提交回答并继续节点执行。
import { useState, type FormEvent } from 'react';
import { CircleAlert, History, Send, X } from 'lucide-react';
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
  const [answer, setAnswer] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = detail.pending_question;
  if (!pending) return null;
  const node = detail.nodes.find((item) => item.id === pending.node_run_id);
  const recent = detail.messages
    .filter((message) => message.node_run_id === pending.node_run_id)
    .slice(-4);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pending || !answer.trim()) return;
    setBusy(true);
    setError('');
    try {
      await runsApi.answer(detail.run.id, pending.node_run_id, answer.trim());
      await onAnswered();
      onClose();
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  return (
    <Modal onClose={onClose} label="回答 Agent 提问" className="workspace-dialog answer-dialog">
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div className="answer-title">
            <span className="alert-mark" aria-hidden="true">
              !
            </span>
            <div>
              <p className="muted">{node?.name ?? 'Agent'} / 等待回答</p>
              <h2>Agent 需要补充信息</h2>
            </div>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body answer-body">
          <div className="answer-question">
            <CircleAlert size={17} />
            <p>{pending.question}</p>
          </div>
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
          <label className="wf-field">
            <span>你的回答</span>
            <textarea
              rows={5}
              autoFocus
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="回答后，当前节点会从原来的会话继续执行"
            />
          </label>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">提交后节点从原会话继续</span>
          <div>
            <button
              type="button"
              className="text-button"
              onClick={() => onOpenHistory(pending.node_run_id)}
            >
              <History size={14} />
              历史记录
            </button>
            <button type="button" onClick={onClose} disabled={busy}>
              取消
            </button>
            <button type="submit" className="primary" disabled={busy || !answer.trim()}>
              <Send size={15} />
              {busy ? '提交中…' : '提交回答'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
