// 以弹窗查看单个节点的对话、产物和尝试记录。
import { useEffect, useState } from 'react';
import { Check, CircleAlert, FileText, PencilLine, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import {
  runsApi,
  type Artifact,
  type Attempt,
  type RunDetail,
  type RunMessage,
} from '../../api/workflows';
import { Modal } from '../../components/Modal';
import { MessageBubble } from './MessageBubble';
import { statusLabel } from './status';

type Tab = 'conversation' | 'artifacts' | 'attempts';

export function NodeDetailDialog({
  detail,
  nodeRunId,
  initialTab = 'conversation',
  onReviewed,
  onClose,
}: {
  detail: RunDetail;
  nodeRunId: string;
  initialTab?: Tab;
  onReviewed: () => Promise<void> | void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>(initialTab);
  const [preview, setPreview] = useState<{ id: string; content: string } | null>(null);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');
  const [reviewing, setReviewing] = useState(false);
  const [reviewError, setReviewError] = useState('');
  const [threadMessages, setThreadMessages] = useState<RunMessage[] | null>(null);
  const [threadLoading, setThreadLoading] = useState(false);

  useEffect(() => {
    setTab(initialTab);
    setPreview(null);
    setError('');
    setFeedback('');
    setReviewError('');
    setThreadMessages(null);
    setThreadLoading(false);
  }, [nodeRunId, initialTab]);

  const node = detail.nodes.find((item) => item.id === nodeRunId);
  if (!node) return null;
  const nodeId = node.id;
  const messages = detail.messages.filter((item) => item.node_run_id === node.id);
  const attempts = (detail.attempts ?? []).filter((item) => item.node_run_id === node.id);
  const artifacts = detail.artifacts.filter((item) => item.node_run_id === node.id);
  const conversation = (detail.conversations ?? []).find(
    (item) => item.id === node.conversation_id,
  );

  async function toggleThread() {
    if (threadMessages) {
      setThreadMessages(null);
      return;
    }
    if (!conversation) return;
    setThreadLoading(true);
    setError('');
    try {
      const loaded = await runsApi.conversation(conversation.id);
      setThreadMessages(loaded.messages);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setThreadLoading(false);
    }
  }

  async function openArtifact(artifact: Artifact) {
    try {
      const content = await runsApi.artifact(detail.run.id, artifact.id);
      setPreview({ id: artifact.id, content });
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function decide(action: 'approve' | 'changes') {
    if (action === 'changes' && !feedback.trim()) {
      setReviewError('请填写修改意见');
      return;
    }
    setReviewing(true);
    setReviewError('');
    try {
      await runsApi.review(detail.run.id, nodeId, {
        action,
        feedback: action === 'changes' ? feedback.trim() : '',
      });
      setFeedback('');
      await onReviewed();
    } catch (reason) {
      setReviewError(errorMessage(reason));
    } finally {
      setReviewing(false);
    }
  }

  return (
    <Modal
      onClose={onClose}
      label={`${node.name} 节点详情`}
      className="workspace-dialog node-detail-dialog"
    >
      <header className="dialog-header">
        <div>
          <p className="muted">节点对话 / {node.name}</p>
          <h2>{node.name}</h2>
        </div>
        <div className="dialog-head-actions">
          <span className={`status-pill ${node.status}`}>{statusLabel(node.status)}</span>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </div>
      </header>
      {node.status === 'waiting_review' && (
        <section className="review-panel" aria-label="节点待确认">
          <div className="review-heading">
            <CircleAlert size={18} />
            <div>
              <strong>节点已完成，等待你的确认</strong>
              <small>通过后进入下一节点；也可以继续讨论并要求修改。</small>
            </div>
          </div>
          <textarea
            value={feedback}
            onChange={(event) => setFeedback(event.target.value)}
            placeholder="要求修改时填写具体意见；直接通过可留空"
            rows={3}
          />
          {reviewError && (
            <div className="error-box" role="alert">
              {reviewError}
            </div>
          )}
          <div className="review-actions">
            <button
              type="button"
              className="primary"
              disabled={reviewing}
              onClick={() => void decide('approve')}
            >
              <Check size={15} />
              通过并继续
            </button>
            <button
              type="button"
              disabled={reviewing || !feedback.trim()}
              onClick={() => void decide('changes')}
            >
              <PencilLine size={15} />
              要求修改
            </button>
          </div>
        </section>
      )}
      <div className="detail-tabs" role="tablist">
        {(
          [
            ['conversation', `对话 ${messages.length}`],
            ['artifacts', `产物 ${artifacts.length}`],
            ['attempts', `尝试 ${attempts.length}`],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? 'active' : ''}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="dialog-body node-detail-body">
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        {tab === 'conversation' && (
          <>
            {conversation && conversation.message_count > messages.length && (
              <div className="thread-banner">
                <span>持久对话线程 · 共 {conversation.message_count} 条消息，包含历史运行</span>
                <button type="button" onClick={() => void toggleThread()} disabled={threadLoading}>
                  {threadLoading ? '读取中…' : threadMessages ? '只看本次' : '查看全部'}
                </button>
              </div>
            )}
            {threadMessages ? (
              <div className="message-list">
                {threadMessages.map((message) => (
                  <MessageBubble key={message.id} message={message} />
                ))}
              </div>
            ) : (
              <Conversation messages={messages} attempts={attempts} />
            )}
          </>
        )}
        {tab === 'artifacts' && (
          <section className="artifact-block">
            {artifacts.map((artifact) => (
              <button
                key={artifact.id}
                type="button"
                className={`artifact-row ${preview?.id === artifact.id ? 'active' : ''}`}
                onClick={() => void openArtifact(artifact)}
              >
                <FileText size={15} />
                <span>{artifact.format === 'json' ? 'JSON 产物' : '文本产物'}</span>
                <small>{artifact.size} B</small>
              </button>
            ))}
            {!artifacts.length && <p className="muted">这个节点还没有正式产物。</p>}
            {preview && <pre className="artifact-preview inset-preview">{preview.content}</pre>}
          </section>
        )}
        {tab === 'attempts' && (
          <section className="attempt-list">
            {attempts.map((attempt) => (
              <AttemptRow key={attempt.id} attempt={attempt} />
            ))}
            {!attempts.length && <p className="muted">这个节点还没有执行尝试。</p>}
          </section>
        )}
      </div>
      <footer className="dialog-footer">
        <span className="muted">
          {node.status === 'waiting_review'
            ? '确认后进入下一节点；要求修改会保留旧尝试'
            : '运行记录只读，重试会保留旧尝试'}
        </span>
        <div>
          <button type="button" onClick={onClose}>
            关闭
          </button>
        </div>
      </footer>
    </Modal>
  );
}

function Conversation({ messages, attempts }: { messages: RunMessage[]; attempts: Attempt[] }) {
  if (!messages.length) return <p className="muted">这个节点还没有消息。</p>;
  if (!attempts.length) {
    return (
      <div className="message-list">
        {messages.map((message) => (
          <MessageBubble key={message.id} message={message} />
        ))}
      </div>
    );
  }
  const known = new Set(attempts.map((attempt) => attempt.id));
  const orphan = messages.filter((message) => !known.has(message.attempt_id));
  return (
    <div className="message-list">
      {attempts.map((attempt) => {
        const group = messages.filter((message) => message.attempt_id === attempt.id);
        return (
          <section key={attempt.id} className="attempt-group">
            <div className="attempt-heading">
              尝试 {attempt.attempt_no}
              <small>{statusLabel(attempt.status)}</small>
            </div>
            {group.map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))}
            {!group.length && <p className="muted">本次尝试没有消息。</p>}
          </section>
        );
      })}
      {!!orphan.length && (
        <section className="attempt-group">
          <div className="attempt-heading">其他消息</div>
          {orphan.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))}
        </section>
      )}
    </div>
  );
}

function AttemptRow({ attempt }: { attempt: Attempt }) {
  return (
    <div className="attempt-row">
      <strong>尝试 {attempt.attempt_no}</strong>
      <span className={`status-pill ${attempt.status}`}>{statusLabel(attempt.status)}</span>
      <small>
        {attempt.started_at ? new Date(attempt.started_at).toLocaleString('zh-CN') : '—'}
      </small>
      {attempt.error && <span className="attempt-error">{attempt.error}</span>}
    </div>
  );
}
