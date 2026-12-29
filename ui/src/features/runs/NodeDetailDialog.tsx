// 以弹窗查看单个节点访问的对话、产物、尝试、交接与验收操作。
import { useEffect, useState } from 'react';
import {
  ArrowRight,
  Check,
  CircleAlert,
  FileText,
  FolderOpen,
  PencilLine,
  RotateCcw,
  X,
} from 'lucide-react';
import { api, errorMessage } from '../../api/client';
import { artifactDirectory, openInExplorer, useDesktopAvailable } from '../../desktop';
import { formatTime } from '../../format';
import {
  runsApi,
  type Artifact,
  type Attempt,
  type Handoff,
  type RunDetail,
  type RunMessage,
} from '../../api/runs';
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
  const [selectedId, setSelectedId] = useState(nodeRunId);
  const [tab, setTab] = useState<Tab>(initialTab);
  const [preview, setPreview] = useState<{ id: string; content: string } | null>(null);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');
  const [reviewing, setReviewing] = useState(false);
  const [reviewError, setReviewError] = useState('');
  const [threadMessages, setThreadMessages] = useState<RunMessage[] | null>(null);
  const [threadLoading, setThreadLoading] = useState(false);
  const [openingArtifacts, setOpeningArtifacts] = useState(false);
  const desktop = useDesktopAvailable();

  useEffect(() => {
    setSelectedId(nodeRunId);
    setTab(initialTab);
    setPreview(null);
    setError('');
    setFeedback('');
    setReviewError('');
    setThreadMessages(null);
    setThreadLoading(false);
  }, [nodeRunId, initialTab]);

  const anchor = detail.nodes.find((item) => item.id === nodeRunId);
  const node = detail.nodes.find((item) => item.id === selectedId) ?? anchor;
  if (!node || !anchor) return null;
  const visits = detail.nodes.filter((item) => item.node_id === anchor.node_id);
  const nodeId = node.id;
  const nodeName = (id: string) =>
    detail.organization?.nodes.find((entry) => entry.id === id)?.name ?? id;
  const messages = detail.messages.filter((item) => item.node_run_id === node.id);
  const attempts = (detail.attempts ?? []).filter((item) => item.node_run_id === node.id);
  const artifacts = detail.artifacts.filter((item) => item.node_run_id === node.id);
  const handoffs = (detail.handoffs ?? []).filter((item) => item.source_node_run_id === node.id);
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

  async function openArtifactDirectory() {
    const first = artifacts[0];
    if (!first || openingArtifacts) return;
    setOpeningArtifacts(true);
    setError('');
    try {
      const catalog = await api.catalog();
      const directory = artifactDirectory(catalog.data_directory, first.path);
      const ok = await openInExplorer(directory);
      if (!ok) setError('无法打开产物目录，目录可能已被移动或删除');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setOpeningArtifacts(false);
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

  async function resolveLimit() {
    setReviewing(true);
    setReviewError('');
    try {
      await runsApi.resolveLimit(detail.run.id, nodeId);
      await onReviewed();
    } catch (reason) {
      setReviewError(errorMessage(reason));
    } finally {
      setReviewing(false);
    }
  }

  async function retry() {
    setReviewing(true);
    setReviewError('');
    try {
      await runsApi.retry(detail.run.id, nodeId);
      await onReviewed();
    } catch (reason) {
      setReviewError(errorMessage(reason));
    } finally {
      setReviewing(false);
    }
  }

  const limitPause = node.limit_pause as { message?: string } | null | undefined;

  return (
    <Modal
      onClose={onClose}
      label={`${node.name} 节点详情`}
      className="workspace-dialog node-detail-dialog"
    >
      <header className="dialog-header">
        <div>
          <p className="muted">
            节点访问 #{node.visit_no} / {node.name}
          </p>
          <h2>{node.name}</h2>
        </div>
        <div className="dialog-head-actions">
          {visits.length > 1 && (
            <select
              className="visit-select"
              aria-label="选择节点访问"
              value={selectedId}
              onChange={(event) => {
                setSelectedId(event.target.value);
                setThreadMessages(null);
              }}
            >
              {visits.map((visit) => (
                <option key={visit.id} value={visit.id}>
                  第 {visit.visit_no} 次 · {statusLabel(visit.status)}
                </option>
              ))}
            </select>
          )}
          <span className={`status-pill ${node.status}`}>{statusLabel(node.status)}</span>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </div>
      </header>
      {node.status === 'waiting_review' && limitPause && (
        <section className="review-panel limit" aria-label="交接上限确认">
          <div className="review-heading">
            <CircleAlert size={18} />
            <div>
              <strong>已达到交接上限</strong>
              <small>{limitPause.message || '确认后可继续生效交接。'}</small>
            </div>
          </div>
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
              onClick={() => void resolveLimit()}
            >
              <Check size={15} />
              确认继续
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
          <textarea
            value={feedback}
            onChange={(event) => setFeedback(event.target.value)}
            placeholder="如需让节点重做，可填写修改意见"
            rows={2}
          />
        </section>
      )}
      {node.status === 'waiting_review' && !limitPause && (
        <section className="review-panel" aria-label="节点待确认">
          <div className="review-heading">
            <CircleAlert size={18} />
            <div>
              <strong>本轮已完成，等待你的验收</strong>
              <small>通过后交接才生效；要求修改会丢弃本次交接建议并在同一会话重做。</small>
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
              通过并生效交接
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
      {node.status === 'failed' && (
        <section className="review-panel retry" aria-label="失败重试">
          <div className="review-heading">
            <CircleAlert size={18} />
            <div>
              <strong>节点执行失败</strong>
              <small>{node.error || '节点执行失败'}</small>
            </div>
          </div>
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
              onClick={() => void retry()}
            >
              <RotateCcw size={15} />
              重试节点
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
            {!!handoffs.length && (
              <div className="visit-handoffs">
                {handoffs.map((item: Handoff) => (
                  <div key={item.id} className={`visit-handoff ${item.status}`}>
                    <ArrowRight size={13} />
                    <span>
                      交接给 <strong>{nodeName(item.target_node_id)}</strong>：{item.summary}
                    </span>
                    <em>{statusLabel(item.status)}</em>
                  </div>
                ))}
              </div>
            )}
            {conversation && (
              <div className="thread-banner">
                <span>
                  持久成员线程 · 共 {conversation.message_count} 条消息（包含历史运行），只读
                </span>
                <button type="button" onClick={() => void toggleThread()} disabled={threadLoading}>
                  {threadLoading ? '读取中…' : threadMessages ? '只看本次访问' : '查看完整持久线程'}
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
            {desktop && !!artifacts.length && (
              <div className="artifact-actions">
                <button
                  type="button"
                  disabled={openingArtifacts}
                  onClick={() => void openArtifactDirectory()}
                >
                  <FolderOpen size={14} />
                  {openingArtifacts ? '打开中…' : '打开产物目录'}
                </button>
              </div>
            )}
            {artifacts.map((artifact) => (
              <button
                key={artifact.id}
                type="button"
                className={`artifact-row ${preview?.id === artifact.id ? 'active' : ''}`}
                onClick={() => void openArtifact(artifact)}
              >
                <FileText size={15} />
                <span>文本产物</span>
                <small>{artifact.size} B</small>
              </button>
            ))}
            {!artifacts.length && <p className="muted">这个节点访问还没有正式产物。</p>}
            {preview && <pre className="artifact-preview inset-preview">{preview.content}</pre>}
          </section>
        )}
        {tab === 'attempts' && (
          <section className="attempt-list">
            {attempts.map((attempt) => (
              <AttemptRow key={attempt.id} attempt={attempt} />
            ))}
            {!attempts.length && <p className="muted">这个节点访问还没有执行尝试。</p>}
          </section>
        )}
      </div>
      <footer className="dialog-footer">
        <span className="muted">节点访问结束并验收通过后交接才生效；重试保留旧尝试</span>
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
  if (!messages.length) return <p className="muted">这个节点访问还没有消息。</p>;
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
      <small>{formatTime(attempt.started_at)}</small>
      {attempt.error && <span className="attempt-error">{attempt.error}</span>}
    </div>
  );
}
