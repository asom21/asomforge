// 展示运行状态、节点对话、提问回答和正式产物。
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  CircleAlert,
  FileText,
  LoaderCircle,
  RefreshCw,
  RotateCcw,
  Square,
} from 'lucide-react';
import { errorMessage } from '../../api/client';
import {
  runsApi,
  streamRunEvents,
  type Artifact,
  type RunDetail as RunDetailData,
  type RunMessage,
} from '../../api/workflows';

const statusLabels: Record<string, string> = {
  running: '执行中',
  waiting_input: '等待回答',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
  pending: '等待',
  ready: '就绪',
};

function statusLabel(status: string) {
  return statusLabels[status] ?? status;
}

function timeLabel(value?: string | null) {
  return value ? new Date(value).toLocaleString('zh-CN') : '—';
}

export function RunDetail({
  runId,
  onBack,
  onChanged,
}: {
  runId: string;
  onBack: () => void;
  onChanged: () => void;
}) {
  const [detail, setDetail] = useState<RunDetailData | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [answer, setAnswer] = useState('');
  const [answering, setAnswering] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState<{ id: string; content: string } | null>(null);
  const seq = useRef(0);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const next = await runsApi.detail(runId, signal);
        setDetail(next);
        setSelectedNodeId((current) => {
          if (current && next.nodes.some((node) => node.id === current)) return current;
          return (
            next.nodes.find((node) => node.status === 'waiting_input')?.id ??
            next.nodes.find((node) => node.status === 'running')?.id ??
            next.nodes[0]?.id ??
            null
          );
        });
        setError('');
      } catch (reason) {
        if (!signal?.aborted) setError(errorMessage(reason));
      } finally {
        if (!signal?.aborted) setRefreshing(false);
      }
    },
    [runId],
  );

  useEffect(() => {
    setDetail(null);
    setPreview(null);
    seq.current = 0;
    void load();
  }, [load]);

  useEffect(() => {
    if (!detail || !['running', 'waiting_input'].includes(detail.run.status)) return;
    const controller = new AbortController();
    let timer: number | undefined;
    const refresh = () => {
      if (timer) return;
      timer = window.setTimeout(() => {
        timer = undefined;
        void load(controller.signal);
      }, 150);
    };
    void streamRunEvents(runId, controller.signal, seq.current, (event) => {
      seq.current = event.seq;
      refresh();
    }).catch(() => undefined);
    return () => {
      controller.abort();
      if (timer) window.clearTimeout(timer);
    };
  }, [runId, detail?.run.status, load]);

  const selectedNode = detail?.nodes.find((node) => node.id === selectedNodeId);
  const messages = (detail?.messages ?? []).filter(
    (message) => message.node_run_id === selectedNodeId,
  );
  const artifacts = (detail?.artifacts ?? []).filter(
    (artifact) => artifact.node_run_id === selectedNodeId,
  );
  const pending = detail?.pending_question;

  async function submitAnswer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!pending || !answer.trim()) return;
    setAnswering(true);
    setError('');
    try {
      await runsApi.answer(runId, pending.node_run_id, answer.trim());
      setAnswer('');
      await load();
      onChanged();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setAnswering(false);
    }
  }

  async function cancel() {
    setRefreshing(true);
    try {
      await runsApi.cancel(runId);
      await load();
      onChanged();
    } catch (reason) {
      setError(errorMessage(reason));
      setRefreshing(false);
    }
  }

  async function retry(nodeRunId: string) {
    setRefreshing(true);
    try {
      await runsApi.retry(runId, nodeRunId);
      await load();
      onChanged();
    } catch (reason) {
      setError(errorMessage(reason));
      setRefreshing(false);
    }
  }

  async function openArtifact(artifact: Artifact) {
    try {
      const content = await runsApi.artifact(runId, artifact.id);
      setPreview({ id: artifact.id, content });
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  if (!detail) {
    return (
      <div className="run-page">
        <header className="run-header">
          <button className="icon-button" aria-label="返回" onClick={onBack}>
            <ArrowLeft size={18} />
          </button>
          <div>
            <span className="eyebrow">运行详情</span>
            <h1>正在读取运行…</h1>
          </div>
        </header>
        {error && <div className="flow-banner error">{error}</div>}
        {!error && (
          <div className="run-loading">
            <LoaderCircle className="spin" size={22} />
          </div>
        )}
      </div>
    );
  }

  const terminal = ['succeeded', 'failed', 'canceled'].includes(detail.run.status);

  return (
    <div className="run-page">
      <header className="run-header">
        <button className="icon-button" aria-label="返回流程" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="run-heading">
          <span className="eyebrow">运行详情 · {detail.run.workflow_id.slice(0, 8)}</span>
          <h1>{detail.run.title}</h1>
          <span className="run-time">{timeLabel(detail.run.created_at)}</span>
        </div>
        <div className="run-actions">
          <span className={`status-pill ${detail.run.status}`}>
            {statusLabel(detail.run.status)}
          </span>
          <button
            type="button"
            className="icon-button"
            aria-label="刷新运行"
            title="刷新运行"
            onClick={() => {
              setRefreshing(true);
              void load();
            }}
          >
            <RefreshCw size={16} className={refreshing ? 'spin' : ''} />
          </button>
          {!terminal && (
            <button type="button" className="danger-button" onClick={() => void cancel()}>
              <Square size={14} /> 取消
            </button>
          )}
        </div>
      </header>

      {(error || detail.run.error) && (
        <div className="flow-banner error" role="alert">
          <CircleAlert size={15} /> {error || detail.run.error}
        </div>
      )}

      {pending && (
        <form className="question-banner" onSubmit={(event) => void submitAnswer(event)}>
          <div className="question-mark">?</div>
          <div>
            <span className="eyebrow">Agent 需要补充信息</span>
            <p>{pending.question}</p>
            <textarea
              rows={3}
              value={answer}
              autoFocus
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="回答后，当前节点会从原来的会话继续"
            />
          </div>
          <button type="submit" className="primary" disabled={answering || !answer.trim()}>
            {answering ? '提交中…' : '提交回答'}
          </button>
        </form>
      )}

      <div className="run-body">
        <aside className="run-rail">
          <div className="rail-title">
            <span>执行链路</span>
            <small>{detail.nodes.length} 个节点</small>
          </div>
          {detail.nodes.map((node, index) => (
            <div
              key={node.id}
              className={`run-node-card ${selectedNodeId === node.id ? 'active' : ''}`}
            >
              <button
                type="button"
                className="run-node-main"
                onClick={() => {
                  setSelectedNodeId(node.id);
                  setPreview(null);
                }}
              >
                <span className={`node-status-dot ${node.status}`} />
                <span className="run-node-index">{String(index + 1).padStart(2, '0')}</span>
                <span className="run-node-copy">
                  <strong>{node.name}</strong>
                  <small>
                    {statusLabel(node.status)}
                    {node.attempt_count > 0 ? ` · ${node.attempt_count} 次尝试` : ''}
                  </small>
                </span>
              </button>
              {node.status === 'failed' && (
                <button
                  type="button"
                  className="text-button retry-button"
                  onClick={() => void retry(node.id)}
                  disabled={refreshing}
                >
                  <RotateCcw size={13} /> 重试
                </button>
              )}
            </div>
          ))}
        </aside>

        <section className="run-conversation">
          <header className="conversation-head">
            <div>
              <span className="eyebrow">节点对话</span>
              <h2>{selectedNode?.name ?? '选择一个节点'}</h2>
            </div>
            {selectedNode && (
              <span className={`status-pill ${selectedNode.status}`}>
                {statusLabel(selectedNode.status)}
              </span>
            )}
          </header>
          <div className="message-list">
            {messages.map((message) => (
              <MessageBubble key={message.id} message={message} />
            ))}
            {!messages.length && (
              <div className="conversation-empty">
                <p>这个节点还没有消息。</p>
              </div>
            )}
          </div>
          {!!artifacts.length && (
            <section className="artifact-block">
              <div className="wf-section-label">
                <h3>正式产物</h3>
                <span>{artifacts.length} 个</span>
              </div>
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
            </section>
          )}
          {preview && <pre className="artifact-preview">{preview.content}</pre>}
          {selectedNode?.error && (
            <div className="flow-banner error inset">
              <CircleAlert size={15} /> {selectedNode.error}
            </div>
          )}
          {selectedNode?.status === 'succeeded' && (
            <div className="run-complete-note">
              <CheckCircle2 size={15} /> 该节点已完成并提交产物
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: RunMessage }) {
  const isTool = message.role === 'tool';
  const author = message.role === 'user' ? '你' : isTool ? message.tool_name || '工具' : 'Agent';
  return (
    <article className={`message-bubble ${message.role}`}>
      <div className="message-meta">
        <span>{author}</span>
        {isTool && <small>工具结果</small>}
      </div>
      <div className="message-content">{message.content || '（空消息）'}</div>
      {!!message.tool_calls?.length && (
        <div className="tool-call-list">
          {message.tool_calls.map((call, index) => (
            <span key={String(call['id'] ?? index)} className="tool-call-chip">
              {String(call['name'] ?? '工具调用')}
            </span>
          ))}
        </div>
      )}
    </article>
  );
}
