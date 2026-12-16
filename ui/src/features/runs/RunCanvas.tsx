// 以动态只读画布展示循环协作运行、交接流动、时间线和用户操作。
import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, CircleAlert, Info, Play, Square } from 'lucide-react';
import { errorMessage } from '../../api/client';
import {
  runsApi,
  streamRunEvents,
  type RunDetail as RunDetailData,
  type RunEvent,
} from '../../api/runs';
import { agentPalette, agentSeed } from '../../components/AgentAvatar';
import { FlowCanvas } from '../workflows/FlowCanvas';
import { toRunEdges, toRunNodes, type EdgePulse } from '../workflows/model';
import { AnswerDialog } from './AnswerDialog';
import { HandoffDetailsDialog } from './HandoffDetailsDialog';
import { NodeDetailDialog } from './NodeDetailDialog';
import { RunOverviewDialog } from './RunOverviewDialog';
import { isActiveStatus, statusLabel } from './status';

type NodeTab = 'conversation' | 'artifacts' | 'attempts';

function timeLabel(value?: string | null) {
  return value ? new Date(value).toLocaleString('zh-CN') : '—';
}

function eventText(event: RunEvent, detail: RunDetailData): string {
  const payload = event.payload as Record<string, unknown>;
  const nodeName = (id?: string | null) =>
    detail.nodes.find((node) => node.id === id)?.name ??
    detail.organization?.nodes.find((node) => node.id === id)?.name ??
    '成员';
  const memberName = (id?: unknown) =>
    detail.organization?.nodes.find((node) => node.id === id)?.name ?? String(id ?? '成员');
  if (
    event.type === 'run.updated' ||
    event.type === 'run.completed' ||
    event.type === 'run.failed'
  ) {
    return `运行状态：${statusLabel(String(payload.status ?? ''))}`;
  }
  if (event.type === 'run.interrupted') return '运行已中断';
  if (event.type === 'run.canceled') return '运行已取消';
  if (event.type === 'node.updated') {
    return `${nodeName(event.node_run_id)}：${statusLabel(String(payload.status ?? ''))}`;
  }
  if (event.type === 'handoff.proposed') {
    return `交接建议 ${memberName(payload.source_node_id)} → ${memberName(payload.target_node_id)}`;
  }
  if (event.type === 'handoff.pending') {
    return `交接生效 ${memberName(payload.source_node_id)} → ${memberName(payload.target_node_id)}`;
  }
  if (event.type === 'handoff.consumed') {
    return `交接送达 ${memberName(payload.source_node_id)} → ${memberName(payload.target_node_id)}`;
  }
  if (event.type === 'limit.paused') return String(payload.message ?? '达到交接上限，等待确认');
  if (event.type === 'limit.resolved') return '已确认继续执行，提高交接额度';
  if (event.type === 'request.asked') return `${nodeName(event.node_run_id)}：等待回答`;
  if (event.type === 'request.answered') return `${nodeName(event.node_run_id)}：已回答`;
  if (event.type === 'artifact.created') return `${nodeName(event.node_run_id)}：生成产物`;
  if (event.type === 'attempt.started') return `${nodeName(event.node_run_id)}：开始执行尝试`;
  return event.type;
}

export function RunCanvas({
  runId,
  onBack,
  onChanged,
  onOpenInstance,
}: {
  runId: string;
  onBack: () => void;
  onChanged: () => void;
  onOpenInstance: () => void;
}) {
  const [detail, setDetail] = useState<RunDetailData | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [pulses, setPulses] = useState<Record<string, EdgePulse>>({});
  const [error, setError] = useState('');
  const [overviewOpen, setOverviewOpen] = useState(false);
  const [answerOpen, setAnswerOpen] = useState(false);
  const [handoffEdge, setHandoffEdge] = useState<{ source: string; target: string } | null>(null);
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
    setEvents([]);
    setPulses({});
    setOverviewOpen(false);
    setAnswerOpen(false);
    setHandoffEdge(null);
    setNodeDetail(null);
    seq.current = 0;
    previousStatus.current = null;
    void load();
  }, [load]);

  useEffect(() => {
    if (!detail) return;
    const controller = new AbortController();
    const timers: number[] = [];
    let refreshTimer: number | undefined;
    const refresh = () => {
      if (refreshTimer) return;
      refreshTimer = window.setTimeout(() => {
        refreshTimer = undefined;
        void load(controller.signal);
      }, 140);
    };
    void streamRunEvents(runId, controller.signal, seq.current, (event) => {
      seq.current = event.seq;
      setEvents((current) => {
        if (current.some((item) => item.seq === event.seq)) return current;
        return [...current, event].slice(-90);
      });
      if (
        event.type === 'handoff.pending' ||
        event.type === 'handoff.consumed' ||
        event.type === 'handoff.proposed'
      ) {
        const payload = event.payload as Record<string, unknown>;
        const organization = detail.organization;
        const edge = (organization?.edges ?? []).find(
          (item) =>
            item.source === payload.source_node_id && item.target === payload.target_node_id,
        );
        if (edge && organization) {
          const sourceNode = organization.nodes.find((node) => node.id === edge.source);
          const targetNode = organization.nodes.find((node) => node.id === edge.target);
          const from = agentPalette(
            agentSeed(sourceNode ?? { id: edge.source, profile_id: '' }),
          ).solid;
          const to = agentPalette(
            agentSeed(targetNode ?? { id: edge.target, profile_id: '' }),
          ).solid;
          setPulses((current) => ({
            ...current,
            [edge.id]: { id: event.seq, from, to },
          }));
          timers.push(
            window.setTimeout(() => {
              setPulses((current) => {
                if (current[edge.id]?.id !== event.seq) return current;
                const next = { ...current };
                delete next[edge.id];
                return next;
              });
            }, 1500),
          );
        }
      }
      refresh();
    }).catch(() => undefined);
    return () => {
      controller.abort();
      if (refreshTimer) window.clearTimeout(refreshTimer);
      for (const timer of timers) window.clearTimeout(timer);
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
  const limitNode = detail.nodes.find(
    (node) => node.status === 'waiting_review' && node.limit_pause,
  );
  const reviewNode = detail.nodes.find(
    (node) => node.status === 'waiting_review' && !node.limit_pause,
  );
  const organization = detail.organization;
  const graphNodes = organization ? toRunNodes(organization, detail.cards ?? {}, detail.nodes) : [];
  const graphEdges = organization
    ? toRunEdges(organization, detail.nodes, detail.handoffs ?? [], {
        pulses,
        onBadgeClick: (edgeId) => {
          const edge = (organization.edges ?? []).find((item) => item.id === edgeId);
          if (edge) setHandoffEdge({ source: edge.source, target: edge.target });
        },
      })
    : [];
  const timeline = [...events].reverse().slice(0, 24);

  function openVisit(nodeRunId: string, tab: NodeTab = 'conversation') {
    setOverviewOpen(false);
    setAnswerOpen(false);
    setNodeDetail({ id: nodeRunId, tab });
  }

  function selectNode(nodeId: string | null) {
    if (!nodeId) return;
    const visit = [...detail!.nodes].reverse().find((item) => item.node_id === nodeId);
    if (!visit) return;
    if (pending?.node_run_id === visit.id) {
      setAnswerOpen(true);
      return;
    }
    openVisit(visit.id);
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
        <button className="icon-button" aria-label="返回" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="run-heading">
          <span className="eyebrow">{organization?.name ?? '组织运行'}</span>
          <h1>{detail.run.title}</h1>
          <span className="run-time">
            开始于 {timeLabel(detail.run.started_at)} · r{detail.run.organization_revision}
          </span>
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
          {limitNode && (
            <button
              type="button"
              className="alert-button limit"
              onClick={() => openVisit(limitNode.id)}
              title="已达到交接上限"
            >
              <CircleAlert size={16} />
              已达上限
            </button>
          )}
          {reviewNode && (
            <button
              type="button"
              className="review-button"
              onClick={() => openVisit(reviewNode.id)}
              title="有节点等待验收"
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
          <button type="button" onClick={onOpenInstance}>
            组织实例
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
      <div className="run-layout">
        <div className="flow-body run-canvas-body">
          {organization ? (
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
              <div className="canvas-legend">
                <span>
                  <i className="legend-dot running" /> 执行中
                </span>
                <span>
                  <i className="legend-dot waiting_review" /> 待验收
                </span>
                <span>
                  <i className="legend-dot succeeded" /> 已完成
                </span>
                <span>×数字 = 该边已生效交接次数，可点击查看详情</span>
              </div>
            </section>
          ) : (
            <section className="flow-stage run-canvas-empty">
              <p className="muted">该运行没有可用的组织定义快照。</p>
            </section>
          )}
        </div>
        <aside className="run-timeline" aria-label="运行时间线">
          <div className="timeline-heading">
            <strong>运行时间线</strong>
            {active && <span className="pulse-dot" />}
          </div>
          <div className="timeline-list">
            {timeline.map((event, index) => (
              <div
                key={event.seq}
                className={`timeline-item ${index === 0 && active ? 'latest' : ''}`}
              >
                <i className={`timeline-dot ${event.type.split('.')[0]}`} />
                <div>
                  <span>{eventText(event, detail)}</span>
                  {!!(event.payload as Record<string, unknown>).summary && (
                    <small>{String((event.payload as Record<string, unknown>).summary)}</small>
                  )}
                </div>
              </div>
            ))}
            {!timeline.length && <p className="muted">暂无事件。</p>}
          </div>
        </aside>
      </div>
      {overviewOpen && (
        <RunOverviewDialog
          detail={detail}
          onClose={() => setOverviewOpen(false)}
          onSelectNode={(nodeRunId) => openVisit(nodeRunId, 'conversation')}
        />
      )}
      {answerOpen && (
        <AnswerDialog
          detail={detail}
          onClose={() => setAnswerOpen(false)}
          onAnswered={answered}
          onOpenHistory={(nodeRunId) => openVisit(nodeRunId, 'conversation')}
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
      {handoffEdge && (
        <HandoffDetailsDialog
          detail={detail}
          sourceNodeId={handoffEdge.source}
          targetNodeId={handoffEdge.target}
          onClose={() => setHandoffEdge(null)}
        />
      )}
    </div>
  );
}
