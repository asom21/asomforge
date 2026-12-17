// 在画布上编辑组织模板的成员、协作连线和基础信息。
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowLeft, Check, Plus, Save, Settings2, Sparkles, Trash2, X } from 'lucide-react';
import type { AgentProfile } from '../../api/agents';
import { api, errorMessage, type Resource } from '../../api/client';
import {
  organizationsApi,
  type AgentNode,
  type Edge,
  type Organization,
} from '../../api/organizations';
import { platformsApi, type PlatformSettings } from '../../api/platforms';
import { Modal } from '../../components/Modal';
import { FlowCanvas } from '../workflows/FlowCanvas';
import { NodeEditor } from '../workflows/NodeEditor';
import {
  fromFlow,
  handleSide,
  newAgentNode,
  toEditorEdges,
  toEditorNodes,
  type AgentNodeData,
  type FlowEdgeData,
} from '../workflows/model';
import type { Connection, Edge as FlowEdge, Node } from '@xyflow/react';

function snapshot(
  name: string,
  description: string,
  nodes: Node<AgentNodeData>[],
  edges: FlowEdge<FlowEdgeData>[],
): string {
  const flow = fromFlow(nodes, edges);
  return JSON.stringify({ name: name.trim(), description, nodes: flow.nodes, edges: flow.edges });
}

export function OrganizationEditor({
  organization,
  agents,
  onBack,
  onSaved,
  onDeleted,
}: {
  organization: Organization;
  agents: AgentProfile[];
  onBack: () => void;
  onSaved: (saved: Organization) => void;
  onDeleted: () => void;
}) {
  const [nodes, setNodes] = useState<Node<AgentNodeData>[]>(() => toEditorNodes(organization));
  const [edges, setEdges] = useState<FlowEdge<FlowEdgeData>[]>(() => toEditorEdges(organization));
  const [name, setName] = useState(organization.name);
  const [description, setDescription] = useState(organization.description);
  const [revision, setRevision] = useState(organization.revision);
  const [baseline, setBaseline] = useState(() =>
    snapshot(
      organization.name,
      organization.description,
      toEditorNodes(organization),
      toEditorEdges(organization),
    ),
  );
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [skills, setSkills] = useState<Resource[]>([]);
  const [platforms, setPlatforms] = useState<PlatformSettings[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const viewportCenter = useRef<(() => { x: number; y: number } | null) | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([api.list('skills', controller.signal), platformsApi.list()])
      .then(([nextSkills, catalog]) => {
        if (controller.signal.aborted) return;
        setSkills(nextSkills.filter((item) => item.enabled));
        setPlatforms(catalog.platforms);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const nextNodes = toEditorNodes(organization);
    const nextEdges = toEditorEdges(organization);
    setNodes(nextNodes);
    setEdges(nextEdges);
    setName(organization.name);
    setDescription(organization.description);
    setRevision(organization.revision);
    setBaseline(snapshot(organization.name, organization.description, nextNodes, nextEdges));
    setEditingNodeId((current) =>
      current && organization.nodes.some((node) => node.id === current) ? current : null,
    );
    setSelectedEdgeId(null);
  }, [organization]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 2800);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const currentSnapshot = snapshot(name, description, nodes, edges);
  const dirty = currentSnapshot !== baseline;
  const editingNode = nodes.find((node) => node.id === editingNodeId)?.data.node;

  function applyNode(next: AgentNode) {
    setNodes((current) =>
      current.map((node) => (node.id === next.id ? { ...node, data: { node: next } } : node)),
    );
    setEditingNodeId(null);
  }

  function deleteNode() {
    if (!editingNodeId || !window.confirm('删除该成员及相连协作线？')) return;
    setNodes((current) => current.filter((node) => node.id !== editingNodeId));
    setEdges((current) =>
      current.filter((edge) => edge.source !== editingNodeId && edge.target !== editingNodeId),
    );
    setEditingNodeId(null);
  }

  function addNode() {
    const node = newAgentNode(nodes.length);
    const center = viewportCenter.current?.();
    const width = node.width ?? 238;
    const height = node.height ?? 108;
    const position = center
      ? { x: Math.round(center.x - width / 2), y: Math.round(center.y - height / 2) }
      : { x: 120, y: 140 };
    setNodes((current) => [
      ...current,
      {
        id: node.id,
        type: 'agent',
        position,
        width,
        ...(node.height ? { height: node.height } : {}),
        data: { node },
      },
    ]);
    setEditingNodeId(node.id);
    setSelectedEdgeId(null);
  }

  function connect(connection: Connection) {
    const { source, target } = connection;
    if (!source || !target) return;
    if (source === target) {
      setError('成员不能连接到自身');
      return;
    }
    if (edges.some((edge) => edge.source === source && edge.target === target)) {
      setError('同一对成员之间只能有一条协作线');
      return;
    }
    const edge: Edge = {
      id: crypto.randomUUID(),
      source,
      target,
      source_handle: handleSide(connection.sourceHandle, 'right'),
      target_handle: handleSide(connection.targetHandle, 'left'),
    };
    const nextEdges = toEditorEdges({
      ...organization,
      edges: [...edges.map((item) => item.data?.edge).filter((item): item is Edge => !!item), edge],
    });
    setEdges(nextEdges);
    setSelectedEdgeId(edge.id);
    setEditingNodeId(null);
    setError('');
  }

  function deleteEdge() {
    if (!selectedEdgeId) return;
    setEdges((current) => current.filter((edge) => edge.id !== selectedEdgeId));
    setSelectedEdgeId(null);
  }

  async function save(): Promise<Organization | null> {
    if (!dirty) return organization;
    if (!name.trim()) {
      setError('请填写组织名称');
      return null;
    }
    if (!nodes.length) {
      setError('组织至少需要一个成员');
      return null;
    }
    setSaving(true);
    setError('');
    try {
      const { nodes: draftNodes, edges: draftEdges } = fromFlow(nodes, edges);
      const saved = await organizationsApi.update(organization.id, {
        name: name.trim(),
        description,
        revision,
        nodes: draftNodes,
        edges: draftEdges,
      });
      setRevision(saved.revision);
      setBaseline(currentSnapshot);
      setNotice('组织模板已保存；已有实例需显式升级后才会使用新版本');
      onSaved(saved);
      return saved;
    } catch (reason) {
      setError(errorMessage(reason));
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!window.confirm(`删除组织模板“${name}”？已有实例引用时无法删除。`)) return;
    try {
      await organizationsApi.remove(organization.id);
      onDeleted();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <div className="flow-page">
      <header className="flow-header">
        <button className="icon-button" aria-label="返回组织列表" onClick={onBack}>
          <ArrowLeft size={18} />
        </button>
        <div className="flow-heading">
          <h1 className="flow-title">{name || '未命名组织'}</h1>
          <span className="flow-subtitle">
            <Sparkles size={13} /> 全局组织模板 · 协作图允许成环 · r{revision} · {nodes.length}{' '}
            个成员
          </span>
        </div>
        <div className="flow-actions">
          <button type="button" onClick={() => setSettingsOpen(true)}>
            <Settings2 size={15} />
            组织设置
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving || !dirty}
            title={dirty ? undefined : '没有需要保存的修改'}
          >
            <Save size={15} />
            {saving ? '保存中…' : '保存'}
          </button>
          <button
            type="button"
            className="icon-button danger-icon"
            aria-label="删除组织"
            title="删除组织"
            onClick={() => void remove()}
          >
            <Trash2 size={16} />
          </button>
        </div>
      </header>
      {(error || notice) && (
        <div className={`flow-banner ${error ? 'error' : 'success'}`} role="status">
          {error || notice}
        </div>
      )}
      <div className="flow-body">
        <section className="flow-stage">
          <div className="canvas-toolbar">
            <button type="button" onClick={addNode}>
              <Plus size={15} /> 添加成员
            </button>
            <span>
              从节点四边端点连线定义可交接方向；允许成员互相连接形成环，Agent 会按名片自行决定下游
            </span>
            {selectedEdgeId && (
              <button type="button" className="danger-button" onClick={deleteEdge}>
                <Trash2 size={14} /> 删除连线
              </button>
            )}
          </div>
          <FlowCanvas
            nodes={nodes}
            edges={edges}
            onNodesChange={(changes) => setNodes((current) => changes.applyTo(current))}
            onEdgesChange={(changes) => setEdges((current) => changes.applyTo(current))}
            onConnect={connect}
            onSelectNode={(id) => {
              setEditingNodeId(id);
              setSelectedEdgeId(null);
            }}
            onSelectEdge={(id) => {
              setSelectedEdgeId(id);
              setEditingNodeId(null);
            }}
            onReady={(getCenter) => {
              viewportCenter.current = getCenter;
            }}
          />
        </section>
      </div>
      {editingNode && (
        <NodeEditor
          node={editingNode}
          agents={agents}
          skills={skills}
          platforms={platforms}
          onApply={applyNode}
          onClose={() => setEditingNodeId(null)}
          onDelete={deleteNode}
        />
      )}
      {settingsOpen && (
        <OrganizationSettingsDialog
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
    </div>
  );
}

function OrganizationSettingsDialog({
  name,
  description,
  onApply,
  onClose,
}: {
  name: string;
  description: string;
  onApply: (name: string, description: string) => void;
  onClose: () => void;
}) {
  const [nextName, setNextName] = useState(name);
  const [nextDescription, setNextDescription] = useState(description);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!nextName.trim()) return;
    onApply(nextName.trim(), nextDescription);
  }

  return (
    <Modal onClose={onClose} label="组织设置" className="workspace-dialog">
      <form onSubmit={submit}>
        <header className="dialog-header">
          <div>
            <p className="muted">全局组织模板</p>
            <h2>组织设置</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body">
          <label className="wf-field">
            <span>组织名称</span>
            <input
              value={nextName}
              maxLength={120}
              autoFocus
              onChange={(event) => setNextName(event.target.value)}
            />
          </label>
          <label className="wf-field">
            <span>组织说明</span>
            <textarea
              rows={5}
              value={nextDescription}
              onChange={(event) => setNextDescription(event.target.value)}
              placeholder="描述这个组织负责的工作和协作方式"
            />
          </label>
        </div>
        <footer className="dialog-footer">
          <span className="muted">保存后模板 revision 会增加</span>
          <div>
            <button type="button" onClick={onClose}>
              取消
            </button>
            <button type="submit" className="primary" disabled={!nextName.trim()}>
              <Check size={15} />
              应用
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
