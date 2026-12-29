// 展示组织实例的 worktree、成员名片线程、新任务入口和运行列表。
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  ArrowLeft,
  ArrowUpCircle,
  CircleAlert,
  FolderOpen,
  GitBranch,
  Play,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import type { AgentProfile } from '../../api/agents';
import { errorMessage } from '../../api/client';
import { openInExplorer, useDesktopAvailable } from '../../desktop';
import { formatTime } from '../../format';
import { instancesApi, type OrganizationInstance } from '../../api/instances';
import type { AgentCard, AgentNode, Organization } from '../../api/organizations';
import {
  runsApi,
  type Conversation,
  type NodeRun,
  type RunDetail,
  type RunSummary,
} from '../../api/runs';
import { AgentAvatar, agentSeed } from '../../components/AgentAvatar';
import { isBusyStatus, statusLabel } from '../runs/status';
import { nodeStatusLabels } from '../workflows/model';
import { MemberThreadDialog } from './MemberThreadDialog';

export function InstancePage({
  instance,
  organization,
  agents,
  onBack,
  onOpenRun,
  onStarted,
  onUpdated,
  onDeleted,
}: {
  instance: OrganizationInstance;
  organization: Organization | null;
  agents: AgentProfile[];
  onBack: () => void;
  onOpenRun: (runId: string) => void;
  onStarted: (run: RunSummary) => void;
  onUpdated: (instance: OrganizationInstance) => void;
  onDeleted: () => void;
}) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [latestDetail, setLatestDetail] = useState<RunDetail | null>(null);
  const [input, setInput] = useState('');
  const [title, setTitle] = useState('');
  const [starting, setStarting] = useState(false);
  const [upgrading, setUpgrading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [threadNode, setThreadNode] = useState<AgentNode | null>(null);
  const desktop = useDesktopAvailable();
  const snapshot = instance.organization_snapshot ?? organization;
  const nodes = snapshot?.nodes ?? [];
  const cards = new Map<string, AgentCard>(
    Object.entries(latestDetail?.cards ?? {}) as [string, AgentCard][],
  );

  const load = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const [nextRuns, nextConversations] = await Promise.all([
          runsApi.list({ instanceId: instance.id }, signal),
          runsApi.listConversations({ instanceId: instance.id }, signal),
        ]);
        setRuns(nextRuns);
        setConversations(nextConversations);
        const active = nextRuns.find((run) => isBusyStatus(run.status)) ?? nextRuns[0];
        if (active) {
          const detail = await runsApi.detail(active.id, signal);
          setLatestDetail(detail);
        } else {
          setLatestDetail(null);
        }
        setError('');
      } catch (reason) {
        if (!signal?.aborted) setError(errorMessage(reason));
      }
    },
    [instance.id],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const busyRun = runs.find((run) => isBusyStatus(run.status)) ?? null;
  const busy = !!busyRun;

  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(timer);
  }, [busy, load]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 3200);
    return () => window.clearTimeout(timer);
  }, [notice]);

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!input.trim() || busy) return;
    setStarting(true);
    setError('');
    try {
      const run = await runsApi.start(instance.id, {
        input: input.trim(),
        title: title.trim() || undefined,
      });
      setInput('');
      setTitle('');
      const summary: RunSummary = {
        id: run.id,
        organization_id: run.organization_id,
        instance_id: run.instance_id,
        workspace_id: run.workspace_id,
        title: run.title,
        status: run.status,
        visit_count: 1,
        handoff_count: 0,
        created_at: run.created_at ?? new Date().toISOString(),
        finished_at: run.finished_at ?? null,
      };
      setRuns((current) => [summary, ...current]);
      onStarted(summary);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setStarting(false);
    }
  }

  async function upgrade() {
    if (!organization) return;
    setUpgrading(true);
    setError('');
    try {
      const saved = await instancesApi.upgrade(instance.id, organization.revision);
      setNotice(`已升级到组织 r${saved.organization_revision}`);
      onUpdated(saved);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setUpgrading(false);
    }
  }

  async function remove() {
    if (
      !window.confirm(`删除组织实例“${instance.name}”？实例工作树将被移除，分支和历史记录保留。`)
    ) {
      return;
    }
    setError('');
    try {
      await instancesApi.remove(instance.id);
      onDeleted();
    } catch (reason) {
      const message = errorMessage(reason);
      if (message.includes('未提交修改')) {
        if (!window.confirm('工作树存在未提交修改。确认强制删除实例（保留分支）？')) return;
        try {
          await instancesApi.remove(instance.id, true);
          onDeleted();
          return;
        } catch (second) {
          setError(errorMessage(second));
          return;
        }
      }
      setError(message);
    }
  }

  async function openWorktree() {
    setError('');
    setNotice('');
    const ok = await openInExplorer(instance.worktree_path);
    if (!ok) setError('无法打开目录，目录可能已被移动或删除');
  }

  const visitsByNode = new Map<string, NodeRun[]>();
  for (const visit of latestDetail?.nodes ?? []) {
    visitsByNode.set(visit.node_id, [...(visitsByNode.get(visit.node_id) ?? []), visit]);
  }
  const conversationByNode = new Map(conversations.map((item) => [item.node_id, item]));
  const outdated = !!organization && organization.revision > instance.organization_revision;

  return (
    <div className="page-frame instance-page">
      <header className="flow-header instance-header">
        <button className="icon-button" aria-label="返回工作区" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="flow-heading">
          <span className="eyebrow">{organization?.name ?? '组织实例'}</span>
          <h1 className="flow-title">{instance.name}</h1>
          <span className="flow-subtitle">
            固定版本 r{instance.organization_revision}
            {outdated ? ` · 模板已更新到 r${organization?.revision}` : ''} · {nodes.length} 位成员
          </span>
        </div>
        <div className="flow-actions">
          {outdated && (
            <button
              type="button"
              onClick={() => void upgrade()}
              disabled={busy || upgrading}
              title={busy ? '任务执行中不能升级版本' : undefined}
            >
              <ArrowUpCircle size={15} />
              {upgrading ? '升级中…' : `升级到 r${organization?.revision}`}
            </button>
          )}
          <button type="button" aria-label="刷新" title="刷新" onClick={() => void load()}>
            <RefreshCw size={15} />
          </button>
          <button
            type="button"
            className="icon-button danger-icon"
            aria-label="删除实例"
            title="删除实例"
            disabled={busy}
            onClick={() => void remove()}
          >
            <Trash2 size={16} />
          </button>
        </div>
      </header>

      {busyRun && (
        <div className="instance-busy-banner">
          <span className="pulse-dot" />
          <div>
            <strong>实例正在执行任务：{busyRun.title}</strong>
            <small>状态：{statusLabel(busyRun.status)} · 当前任务结束前不能再次发起请求</small>
          </div>
          <button type="button" className="primary" onClick={() => onOpenRun(busyRun.id)}>
            查看运行
          </button>
        </div>
      )}
      {(error || notice) && (
        <div className={`flow-banner ${error ? 'error' : 'success'}`} role="status">
          {error || notice}
        </div>
      )}

      <section className="instance-worktree-bar">
        <span>
          <GitBranch size={14} />
          {instance.worktree_kind === 'worktree' ? instance.worktree_branch : '共享目录（非 git）'}
        </span>
        <code>{instance.worktree_path}</code>
        {desktop && (
          <button
            type="button"
            className="worktree-open-button"
            onClick={() => void openWorktree()}
          >
            <FolderOpen size={13} />
            在资源管理器中打开
          </button>
        )}
      </section>

      <div className="instance-layout">
        <section className="project-panel instance-task-panel">
          <div className="panel-heading">
            <div>
              <h2>新任务</h2>
              <p>每次运行新建 Run，成员节点复用实例内同一个持久线程</p>
            </div>
          </div>
          <form className="instance-composer" onSubmit={(event) => void start(event)}>
            <input
              value={title}
              maxLength={120}
              disabled={busy || starting}
              placeholder="任务标题（可选）"
              onChange={(event) => setTitle(event.target.value)}
            />
            <textarea
              rows={5}
              value={input}
              disabled={busy || starting}
              placeholder={
                busy
                  ? '当前任务尚未结束，结束后可以发起新的请求'
                  : '描述本次任务的目标、范围与验收条件'
              }
              onChange={(event) => setInput(event.target.value)}
            />
            <div className="instance-composer-actions">
              <small>
                {busy
                  ? `当前任务${statusLabel(busyRun?.status ?? '')}，实例忙碌中`
                  : '起点成员会收到任务说明；新运行不会自动注入旧运行的产物'}
              </small>
              <button
                type="submit"
                className="primary"
                disabled={busy || starting || !input.trim()}
              >
                <Play size={15} />
                {starting ? '启动中…' : '开始任务'}
              </button>
            </div>
          </form>

          <div className="panel-heading run-list-heading">
            <div>
              <h2>运行记录</h2>
              <p>选择一次运行查看协作画布、交接和验收</p>
            </div>
            <small>{runs.length} 条</small>
          </div>
          <div className="project-run-list">
            {runs.map((run) => (
              <button
                key={run.id}
                type="button"
                className="project-run-row"
                onClick={() => onOpenRun(run.id)}
              >
                <i className={`run-dot ${run.status}`} />
                <span className="project-run-title">{run.title}</span>
                <span className="run-counts">
                  {run.visit_count} 次激活 · {run.handoff_count} 次交接
                </span>
                <span className={`status-pill ${run.status}`}>{statusLabel(run.status)}</span>
                <small>{formatTime(run.created_at)}</small>
              </button>
            ))}
            {!runs.length && (
              <div className="panel-empty">
                <p>还没有运行记录。</p>
                <small>在上方输入任务说明，启动这个实例的第一次运行。</small>
              </div>
            )}
          </div>
        </section>

        <section className="project-panel instance-members-panel">
          <div className="panel-heading">
            <div>
              <h2>组织成员</h2>
              <p>点击成员只读查看它的持久对话线程</p>
            </div>
            <small>{nodes.length} 位</small>
          </div>
          <div className="member-grid">
            {nodes.map((node) => {
              const card = cardFor(node, cards, agents);
              const visits = visitsByNode.get(node.id) ?? [];
              const latest = visits.at(-1);
              const conversation = conversationByNode.get(node.id);
              return (
                <button
                  key={node.id}
                  type="button"
                  className={`member-card ${latest?.status === 'running' ? 'is-running' : ''}`}
                  onClick={() => setThreadNode(node)}
                >
                  <AgentAvatar seed={agentSeed(node)} name={node.name} size={42} />
                  <div className="member-card-body">
                    <strong>{node.name}</strong>
                    <span>{card?.summary || node.prompt.replace(/\s+/g, ' ').slice(0, 62)}</span>
                    {!!card?.capabilities?.length && (
                      <div className="member-tags">
                        {card.capabilities.slice(0, 3).map((item) => (
                          <em key={item}>{item.split('：')[0]}</em>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="member-card-side">
                    {latest ? (
                      <span className={`node-status-chip ${latest.status}`}>
                        <i className="status-dot" />
                        {nodeStatusLabels[latest.status] ?? latest.status}
                      </span>
                    ) : (
                      <span className="node-status-chip idle">
                        <i className="status-dot" />
                        未激活
                      </span>
                    )}
                    <small>
                      {conversation ? `${conversation.message_count} 条消息` : '无会话'}
                      {visits.length > 1 ? ` · ×${visits.length}` : ''}
                    </small>
                  </div>
                </button>
              );
            })}
            {!!latestDetail?.run.status && (
              <p className="member-footnote">
                <CircleAlert size={13} /> 成员状态来自最近一次运行（{latestDetail.run.title}）
              </p>
            )}
          </div>
        </section>
      </div>

      {threadNode && (
        <MemberThreadDialog
          conversationId={conversationByNode.get(threadNode.id)?.id ?? null}
          nodeName={threadNode.name}
          seed={agentSeed(threadNode)}
          onClose={() => setThreadNode(null)}
        />
      )}
    </div>
  );
}

function cardFor(
  node: AgentNode,
  cards: Map<string, AgentCard>,
  agents: AgentProfile[],
): AgentCard | undefined {
  const fromRun = cards.get(node.id);
  if (fromRun) return fromRun;
  if (!node.profile_id) return undefined;
  return agents.find((item) => item.id === node.profile_id)?.card;
}
