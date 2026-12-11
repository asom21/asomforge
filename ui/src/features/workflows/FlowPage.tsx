// 展示流程画布，编辑节点与交接契约，并启动运行。
import { useEffect, useState } from 'react';
import { MarkerType, type Connection, type Edge as FlowEdge, type Node } from '@xyflow/react';
import { ArrowLeft, Plus, Save, Trash2, Play, Settings2, Sparkles } from 'lucide-react';
import type { AgentProfile } from '../../api/agents';
import { api, errorMessage, type Resource } from '../../api/client';
import { platformsApi, type PlatformSettings } from '../../api/platforms';
import {
  runsApi,
  workflowsApi,
  type AgentNode,
  type HandoffContract,
  type Run,
  type RunSummary,
  type Workflow,
} from '../../api/workflows';
import type { Workspace } from '../../api/workspaces';
import { EdgeEditor } from './EdgeEditor';
import { FlowCanvas } from './FlowCanvas';
import { FlowSettingsDialog } from './FlowSettingsDialog';
import { NodeEditor } from './NodeEditor';
import { RunComposer } from './RunComposer';
import {
  defaultContract,
  fromFlow,
  newAgentNode,
  toFlowEdges,
  toFlowNodes,
  type AgentNodeData,
  type FlowEdgeData,
} from './model';

type Resources = {
  skills: Resource[];
  prompts: Resource[];
};

function flowSnapshot(
  name: string,
  description: string,
  nodes: Node<AgentNodeData>[],
  edges: FlowEdge<FlowEdgeData>[],
): string {
  const flow = fromFlow(nodes, edges);
  return JSON.stringify({
    name: name.trim(),
    description,
    nodes: flow.nodes,
    edges: flow.edges,
  });
}

export function FlowPage({
  workflow,
  workspace,
  agents = [],
  previousRuns = [],
  autoRunOpen = false,
  locked = false,
  onBack,
  onSaved,
  onRunStarted,
  onDeleted,
}: {
  workflow: Workflow;
  workspace?: Workspace | null;
  agents?: AgentProfile[];
  previousRuns?: RunSummary[];
  autoRunOpen?: boolean;
  locked?: boolean;
  onBack: () => void;
  onSaved: (workflow: Workflow) => void;
  onRunStarted: (run: Run) => void;
  onDeleted: () => void;
}) {
  const [nodes, setNodes] = useState<Node<AgentNodeData>[]>(() => toFlowNodes(workflow));
  const [edges, setEdges] = useState<FlowEdge<FlowEdgeData>[]>(() => toFlowEdges(workflow));
  const [baseline, setBaseline] = useState(() =>
    flowSnapshot(workflow.name, workflow.description, toFlowNodes(workflow), toFlowEdges(workflow)),
  );
  const [name, setName] = useState(workflow.name);
  const [description, setDescription] = useState(workflow.description);
  const [revision, setRevision] = useState(workflow.revision);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [editingEdgeId, setEditingEdgeId] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [resources, setResources] = useState<Resources>({ skills: [], prompts: [] });
  const [platforms, setPlatforms] = useState<PlatformSettings[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const [runOpen, setRunOpen] = useState(autoRunOpen);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api.list('skills', controller.signal),
      api.list('prompts', controller.signal),
      platformsApi.list(),
    ])
      .then(([skills, prompts, catalog]) => {
        if (controller.signal.aborted) return;
        setResources({
          skills: skills.filter((item) => item.enabled),
          prompts: prompts.filter((item) => item.enabled),
        });
        setPlatforms(catalog.platforms);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const nextNodes = toFlowNodes(workflow);
    const nextEdges = toFlowEdges(workflow);
    setNodes(nextNodes);
    setEdges(nextEdges);
    setName(workflow.name);
    setDescription(workflow.description);
    setRevision(workflow.revision);
    setBaseline(flowSnapshot(workflow.name, workflow.description, nextNodes, nextEdges));
    setEditingNodeId((current) =>
      current && workflow.nodes.some((node) => node.id === current) ? current : null,
    );
    setEditingEdgeId(null);
  }, [workflow.id, workflow.revision]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 2800);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const selectedNode = nodes.find((node) => node.id === editingNodeId)?.data.node;
  const selectedEdge = edges.find((edge) => edge.id === editingEdgeId);
  const currentSnapshot = flowSnapshot(name, description, nodes, edges);
  const dirty = currentSnapshot !== baseline;
  const saveHint = locked
    ? '有运行中的任务，暂不能保存修改'
    : dirty
      ? undefined
      : '没有需要保存的修改';

  function applyNode(next: AgentNode) {
    setNodes((current) =>
      current.map((node) => (node.id === next.id ? { ...node, data: { node: next } } : node)),
    );
    setEditingNodeId(null);
  }

  function deleteNode() {
    if (!editingNodeId || !window.confirm('删除该节点及相连连线？')) return;
    setNodes((current) => current.filter((node) => node.id !== editingNodeId));
    setEdges((current) =>
      current.filter((edge) => edge.source !== editingNodeId && edge.target !== editingNodeId),
    );
    setEditingNodeId(null);
  }

  function addNode() {
    if (locked) return;
    const node = newAgentNode(nodes.length);
    setNodes((current) => [
      ...current,
      {
        id: node.id,
        type: 'agent',
        position: node.position ?? { x: 100, y: 100 },
        data: { node },
      },
    ]);
    setEditingNodeId(node.id);
    setEditingEdgeId(null);
  }

  function connect(connection: Connection) {
    if (locked || !connection.source || !connection.target) return;
    const contract: HandoffContract = defaultContract();
    const edge: FlowEdge<FlowEdgeData> = {
      id: crypto.randomUUID(),
      source: connection.source,
      target: connection.target,
      type: 'smoothstep',
      label: 'text',
      data: { contract },
      markerEnd: { type: MarkerType.ArrowClosed, color: 'var(--edge)' },
      style: { stroke: 'var(--edge)' },
    };
    setEdges((current) => [...current, edge]);
    setEditingEdgeId(edge.id);
    setEditingNodeId(null);
  }

  function applyEdge(next: FlowEdge<FlowEdgeData>) {
    setEdges((current) => current.map((edge) => (edge.id === next.id ? next : edge)));
    setEditingEdgeId(null);
  }

  function deleteEdge() {
    if (!editingEdgeId || !window.confirm('删除这条交接连线？')) return;
    setEdges((current) => current.filter((edge) => edge.id !== editingEdgeId));
    setEditingEdgeId(null);
  }

  async function save(): Promise<Workflow | null> {
    if (!dirty) return workflow;
    if (locked) {
      setError('有运行中的任务，流程定义已锁定');
      return null;
    }
    if (!name.trim()) {
      setError('请填写流程名称');
      return null;
    }
    if (!nodes.length) {
      setError('流程至少需要一个 Agent 节点');
      return null;
    }
    setSaving(true);
    setError('');
    try {
      const { nodes: nextNodes, edges: nextEdges } = fromFlow(nodes, edges);
      const saved = await workflowsApi.update(workflow.id, {
        name: name.trim(),
        description,
        revision,
        nodes: nextNodes,
        edges: nextEdges,
      });
      setRevision(saved.revision);
      setBaseline(currentSnapshot);
      setNotice('流程已保存');
      onSaved(saved);
      return saved;
    } catch (reason) {
      setError(errorMessage(reason));
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function startRun(input: string, title: string, continueRunId?: string) {
    const saved = await save();
    if (!saved) throw new Error('流程保存失败，未启动运行');
    const run = await runsApi.start(saved.id, {
      input,
      title: title || undefined,
      workspace_id: workspace?.id,
      continue_run_id: continueRunId,
    });
    setRunOpen(false);
    onRunStarted(run);
  }

  async function remove() {
    if (!window.confirm(`删除流程“${name}”？历史运行仍会保留。`)) return;
    try {
      await workflowsApi.remove(workflow.id);
      onDeleted();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <div className="flow-page">
      <header className="flow-header">
        <button className="icon-button" aria-label="返回流程列表" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="flow-heading">
          <h1 className="flow-title">{name || '未命名流程'}</h1>
          <span className="flow-subtitle">
            <Sparkles size={13} /> 全局模板 · 有向图 · r{revision} · {nodes.length} 个节点
          </span>
        </div>
        <div className="flow-actions">
          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            disabled={locked}
            title={locked ? '有运行中的任务，暂不能修改流程设置' : undefined}
          >
            <Settings2 size={15} />
            流程设置
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving || locked || !dirty}
            title={saveHint}
          >
            <Save size={15} />
            {saving ? '保存中…' : '保存'}
          </button>
          <button type="button" className="primary" onClick={() => setRunOpen(true)}>
            <Play size={15} /> 运行
          </button>
          <button
            type="button"
            className="icon-button danger-icon"
            aria-label="删除流程"
            disabled={locked}
            onClick={() => void remove()}
          >
            <Trash2 size={16} />
          </button>
        </div>
      </header>
      {locked && (
        <div className="flow-banner locked" role="status">
          有运行中的任务，流程定义已锁定；任务结束后可编辑。
        </div>
      )}
      {(error || notice) && (
        <div className={`flow-banner ${error ? 'error' : 'success'}`} role="status">
          {error || notice}
        </div>
      )}
      <div className="flow-body">
        <section className="flow-stage">
          <div className="canvas-toolbar">
            <button type="button" onClick={addNode} disabled={locked}>
              <Plus size={15} /> 添加节点
            </button>
            <span>
              {locked
                ? '有运行中的任务，当前为只读'
                : '从右侧端点连线；一个节点连出多条会并行执行，汇合节点等待所有分支'}
            </span>
          </div>
          <FlowCanvas
            nodes={nodes}
            edges={edges}
            readOnly={locked}
            onNodesChange={(changes) => setNodes((current) => changes.applyTo(current))}
            onEdgesChange={(changes) => setEdges((current) => changes.applyTo(current))}
            onConnect={connect}
            onSelectNode={(id) => {
              if (locked) return;
              setEditingNodeId(id);
              setEditingEdgeId(null);
            }}
            onSelectEdge={(id) => {
              if (locked) return;
              setEditingEdgeId(id);
              setEditingNodeId(null);
            }}
          />
        </section>
      </div>
      {selectedNode && (
        <NodeEditor
          node={selectedNode}
          agents={agents}
          skills={resources.skills}
          prompts={resources.prompts}
          platforms={platforms}
          onApply={applyNode}
          onClose={() => setEditingNodeId(null)}
          onDelete={deleteNode}
        />
      )}
      {selectedEdge && (
        <EdgeEditor
          edge={selectedEdge}
          onApply={applyEdge}
          onClose={() => setEditingEdgeId(null)}
          onDelete={deleteEdge}
        />
      )}
      {settingsOpen && (
        <FlowSettingsDialog
          name={name}
          description={description}
          onApply={(nextName, nextDescription) => {
            setName(nextName);
            setDescription(nextDescription);
            setSettingsOpen(false);
          }}
          onClose={() => setSettingsOpen(false)}
        />
      )}
      {runOpen && (
        <RunComposer
          workflowName={name}
          workspaceName={workspace?.name}
          previousRuns={previousRuns.filter((run) => run.conversation_count > 0)}
          onClose={() => setRunOpen(false)}
          onStart={startRun}
        />
      )}
    </div>
  );
}
