// 以只读画布展示运行状态，并处理提问、详情、取消和流程跳转。
import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, CircleAlert, Info, PencilLine, Play, Square } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { runsApi, streamRunEvents, type RunDetail as RunDetailData } from '../../api/workflows';
import { FlowCanvas } from '../workflows/FlowCanvas';
import { toRunEdges, toRunNodes } from '../workflows/model';
import { AnswerDialog } from './AnswerDialog';
import { NodeDetailDialog } from './NodeDetailDialog';
import { RunOverviewDialog } from './RunOverviewDialog';
import { isActiveStatus, statusLabel } from './status';

type NodeTab = 'conversation' | 'artifacts' | 'attempts';

function timeLabel(value?: string | null) {
  return value ? new Date(value).toLocaleString('zh-CN') : '—';
}

export function RunCanvas({
  runId,
  onBack,
  onChanged,
  onEditFlow,
}: {
  runId: string;
  onBack: () => void;
  onChanged: () => void;
  onEditFlow: (workflowId: string) => void;
}) {
  const [detail, setDetail] = useState<RunDetailData | null>(null);
  const [error, setError] = useState('');
  const [overviewOpen, setOverviewOpen] = useState(false);
  const [answerOpen, setAnswerOpen] = useState(false);
  const [nodeDetail, setNodeDetail] = useState<{ id: string; tab: NodeTab } | null>(null);
  const seq = useRef(0);
  const previousStatus = useRef<string | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const next = await runsApi.detail(runId, signal);
        setDetail(next);
        setError('');
      } catch (reason) {
        if (!signal?.aborted) setError(errorMessage(reason));
      }
    },
    [runId],
  );

  useEffect(() => {
    setDetail(null);
    setOverviewOpen(false);
    setAnswerOpen(false);
    setNodeDetail(null);
    seq.current = 0;
    previousStatus.current = null;
    void load();
  }, [load]);

  useEffect(() => {
    if (!detail || !isActiveStatus(detail.run.status)) return;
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

  useEffect(() => {
    if (!detail) return;
    if (previousStatus.current === detail.run.status) return;
    previousStatus.current = detail.run.status;
    onChanged();
  }, [detail, onChanged]);

  if (!detail) {
    return (
      <div className="run-page">
        <header className="run-header">
          <button className="icon-button" aria-label="返回" onClick={onBack}>
            <ArrowLeft size={18} />
          </button>
          <div>
            <span className="eyebrow">运行画布</span>
            <h1>正在读取运行…</h1>
          </div>
        </header>
        {error && <div className="flow-banner error">{error}</div>}
      </div>
    );
  }

  const active = isActiveStatus(detail.run.status);
  const interrupted = detail.run.status === 'interrupted';
  const pending = detail.pending_request;
  const reviewNode = detail.nodes.find((node) => node.status === 'waiting_review');
  const graphNodes = detail.workflow ? toRunNodes(detail.workflow, detail.nodes) : [];
  const graphEdges = detail.workflow ? toRunEdges(detail.workflow, detail.nodes) : [];

  function selectNode(nodeId: string | null) {
    if (!nodeId) return;
    const node = detail?.nodes.find((item) => item.node_id === nodeId);
    if (!node) return;
    if (pending?.node_run_id === node.id) {
      setAnswerOpen(true);
      return;
    }
    setNodeDetail({ id: node.id, tab: 'conversation' });
  }

  function openNode(nodeRunId: string, tab: NodeTab) {
    setOverviewOpen(false);
    setAnswerOpen(false);
    setNodeDetail({ id: nodeRunId, tab });
  }

  async function cancel() {
    try {
      await runsApi.cancel(runId);
      await load();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function answered() {
    await load();
    onChanged();
  }

  async function resume() {
    try {
      await runsApi.resume(runId);
      await load();
      onChanged();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <div className="run-page">
      <header className="run-header">
        <button className="icon-button" aria-label="返回任务列表" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="run-heading">
          <span className="eyebrow">{detail.workflow?.name ?? '运行任务'}</span>
          <h1>{detail.run.title}</h1>
          <span className="run-time">开始于 {timeLabel(detail.run.started_at)}</span>
        </div>
        <div className="run-actions">
          {pending && (
            <button
              type="button"
              className="alert-button"
              onClick={() => setAnswerOpen(true)}
              title="有提问待回答"
            >
              <CircleAlert size={16} />
              待回答
            </button>
          )}
          {reviewNode && (
            <button
              type="button"
              className="review-button"
              onClick={() => setNodeDetail({ id: reviewNode.id, tab: 'conversation' })}
              title="有节点等待确认"
            >
              <CircleAlert size={16} />
              待确认
            </button>
          )}
          <span className={`status-pill ${detail.run.status}`}>
            {statusLabel(detail.run.status)}
          </span>
          <button type="button" onClick={() => setOverviewOpen(true)}>
            <Info size={15} />
            详情
          </button>
          <button
            type="button"
            disabled={active}
            title={active ? '运行中的任务不能修改流程定义' : undefined}
            onClick={() => onEditFlow(detail.run.workflow_id)}
          >
            <PencilLine size={15} />
            编辑流程
          </button>
          {interrupted && (
            <button type="button" className="primary" onClick={() => void resume()}>
              <Play size={14} /> 恢复运行
            </button>
          )}
          {active && (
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
      <div className="flow-body run-canvas-body">
        {detail.workflow ? (
          <section className="flow-stage">
            <FlowCanvas
              nodes={graphNodes}
              edges={graphEdges}
              readOnly
              onNodesChange={() => undefined}
              onEdgesChange={() => undefined}
              onConnect={() => undefined}
              onSelectNode={selectNode}
              onSelectEdge={() => undefined}
            />
          </section>
        ) : (
          <section className="flow-stage run-canvas-empty">
            <p className="muted">该运行没有可用的流程定义快照。</p>
          </section>
        )}
      </div>
      {overviewOpen && (
        <RunOverviewDialog
          detail={detail}
          onClose={() => setOverviewOpen(false)}
          onSelectNode={(nodeRunId) => openNode(nodeRunId, 'conversation')}
        />
      )}
      {answerOpen && (
        <AnswerDialog
          detail={detail}
          onClose={() => setAnswerOpen(false)}
          onAnswered={answered}
          onOpenHistory={(nodeRunId) => openNode(nodeRunId, 'conversation')}
        />
      )}
      {nodeDetail && (
        <NodeDetailDialog
          detail={detail}
          nodeRunId={nodeDetail.id}
          initialTab={nodeDetail.tab}
          onReviewed={answered}
          onClose={() => setNodeDetail(null)}
        />
      )}
    </div>
  );
}
