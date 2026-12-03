// 组织流程列表、运行任务和画布/运行详情切换。
import { useCallback, useEffect, useState } from 'react';
import {
  FolderTree,
  Plus,
  SlidersHorizontal,
  Sparkles,
  Workflow as WorkflowIcon,
} from 'lucide-react';
import { api, errorMessage } from '../../api/client';
import {
  runsApi,
  workflowsApi,
  type Run,
  type RunSummary,
  type Workflow,
} from '../../api/workflows';
import { ThemeToggle } from '../../app/ThemeToggle';
import { FlowPage } from './FlowPage';
import { RunCanvas } from '../runs/RunCanvas';
import { isActiveStatus, statusLabel } from '../runs/status';
import { newAgentNode } from './model';

export function Workspace({ onOpenConfiguration }: { onOpenConfiguration: () => void }) {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selectedFlowId, setSelectedFlowId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('flow'),
  );
  const [selectedRunId, setSelectedRunId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('run'),
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [nextWorkflows, nextRuns] = await Promise.all([
        workflowsApi.list(signal),
        runsApi.list(undefined, signal),
      ]);
      setWorkflows(nextWorkflows);
      setRuns(nextRuns);
      setError('');
    } catch (reason) {
      if (!signal?.aborted) setError(errorMessage(reason));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const hasActiveRuns = runs.some((run) => isActiveStatus(run.status));

  useEffect(() => {
    if (!hasActiveRuns) return;
    const timer = window.setInterval(() => void load(), 3000);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns, load]);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (selectedFlowId) url.searchParams.set('flow', selectedFlowId);
    else url.searchParams.delete('flow');
    if (selectedRunId) url.searchParams.set('run', selectedRunId);
    else url.searchParams.delete('run');
    window.history.replaceState(null, '', url);
  }, [selectedFlowId, selectedRunId]);

  const selectedFlow = workflows.find((workflow) => workflow.id === selectedFlowId) ?? null;
  const selectedRun = runs.find((run) => run.id === selectedRunId) ?? null;
  const flowLocked = selectedFlow
    ? runs.some((run) => run.workflow_id === selectedFlow.id && isActiveStatus(run.status))
    : false;

  async function createFlow() {
    try {
      const models = await api.list('models');
      if (!models.length) {
        setError('请先在配置中心添加并启用一个大模型连接');
        return;
      }
      const node = newAgentNode(models[0].id, 0);
      const flow = await workflowsApi.create({
        name: '未命名流程',
        description: '',
        nodes: [node],
        edges: [],
      });
      setWorkflows((current) => [flow, ...current]);
      setSelectedFlowId(flow.id);
      setSelectedRunId(null);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function selectFlow(flow: Workflow) {
    setSelectedFlowId(flow.id);
    setSelectedRunId(null);
  }

  function runStarted(run: Run) {
    setRuns((current) => [
      {
        id: run.id,
        workflow_id: run.workflow_id,
        title: run.title,
        status: run.status,
        created_at: run.created_at ?? new Date().toISOString(),
        finished_at: run.finished_at ?? null,
      },
      ...current.filter((item) => item.id !== run.id),
    ]);
    setSelectedRunId(run.id);
  }

  return (
    <div className="workspace-shell">
      <aside className="workspace-sidebar">
        <div className="workspace-brand">
          <div className="brand-mark">
            <Sparkles size={18} />
          </div>
          <div>
            <strong>AsomForge</strong>
            <small>Agent 工作空间</small>
          </div>
        </div>
        <button className="new-flow-button" onClick={() => void createFlow()}>
          <Plus size={18} />
          新建流程
        </button>
        <div className="sidebar-section-label">
          <FolderTree size={14} /> 流程与运行
        </div>
        <nav className="flow-nav" aria-label="流程列表">
          {workflows.map((flow) => {
            const flowRuns = runs.filter((run) => run.workflow_id === flow.id);
            return (
              <div className="flow-nav-group" key={flow.id}>
                <button
                  className={`flow-nav-item ${selectedFlowId === flow.id ? 'active' : ''}`}
                  onClick={() => selectFlow(flow)}
                >
                  <WorkflowIcon size={15} />
                  <span>{flow.name}</span>
                  <small>{flowRuns.length}</small>
                </button>
                {!!flowRuns.length && (
                  <div className="run-nav">
                    {flowRuns.slice(0, 6).map((run) => (
                      <button
                        key={run.id}
                        className={`run-nav-item ${selectedRunId === run.id ? 'active' : ''}`}
                        onClick={() => {
                          setSelectedFlowId(flow.id);
                          setSelectedRunId(run.id);
                        }}
                      >
                        <i className={`run-dot ${run.status}`} />
                        <span>{run.title}</span>
                        <small>{statusLabel(run.status)}</small>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          {!loading && !workflows.length && (
            <p className="sidebar-empty">还没有流程，点击上方按钮开始。</p>
          )}
        </nav>
        <div className="workspace-sidebar-bottom">
          <button className="sidebar-link" onClick={onOpenConfiguration}>
            <SlidersHorizontal size={15} />
            配置中心
          </button>
          <ThemeToggle />
        </div>
      </aside>
      <main className="workspace-content">
        {error && (
          <div className="flow-banner error workspace-error" role="alert">
            {error}
          </div>
        )}
        {selectedRun ? (
          <RunCanvas
            key={selectedRun.id}
            runId={selectedRun.id}
            onBack={() => setSelectedRunId(null)}
            onChanged={load}
            onEditFlow={(workflowId) => {
              setSelectedFlowId(workflowId);
              setSelectedRunId(null);
            }}
          />
        ) : selectedFlow ? (
          <FlowPage
            key={selectedFlow.id}
            workflow={selectedFlow}
            locked={flowLocked}
            onBack={() => setSelectedFlowId(null)}
            onSaved={(saved) =>
              setWorkflows((current) =>
                current.map((item) => (item.id === saved.id ? saved : item)),
              )
            }
            onRunStarted={runStarted}
            onDeleted={() => {
              setWorkflows((current) => current.filter((item) => item.id !== selectedFlow.id));
              setRuns((current) => current.filter((run) => run.workflow_id !== selectedFlow.id));
              setSelectedFlowId(null);
            }}
          />
        ) : (
          <section className="workspace-empty">
            <div className="empty-orb">
              <WorkflowIcon size={30} />
            </div>
            <p className="eyebrow">运行工作区</p>
            <h1>把 Agent 分工画成一条链</h1>
            <p>
              先新建流程，在画布上连接 Agent
              节点；保存后运行一次，查看每个节点的状态、对话和正式产物。
            </p>
            <button className="primary large-button" onClick={() => void createFlow()}>
              <Plus size={18} />
              新建流程
            </button>
            {loading && <span className="muted">正在读取流程…</span>}
          </section>
        )}
      </main>
    </div>
  );
}
