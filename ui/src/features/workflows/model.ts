// 在组织定义、运行记录与 React Flow 节点、连线之间转换数据。
import { MarkerType, type Edge as FlowEdge, type Node } from '@xyflow/react';
import type { AgentCard, AgentNode, Edge, Organization } from '../../api/organizations';
import type { Handoff, NodeRun } from '../../api/runs';

export const ORGANIZATION_PLATFORM = 'claude_code' as const;

export type AgentNodeData = {
  node: AgentNode;
  card?: AgentCard;
  status?: NodeRun['status'];
  attemptCount?: number;
  visitCount?: number;
  latestVisitNo?: number;
  active?: boolean;
  readOnly?: boolean;
  [key: string]: unknown;
};

export type EdgePulse = { id: number; from: string; to: string };

const HANDLE_SIDES = ['top', 'right', 'bottom', 'left'] as const;
type HandleSide = (typeof HANDLE_SIDES)[number];

export function handleSide(value: string | null | undefined, fallback: HandleSide): HandleSide {
  return HANDLE_SIDES.includes(value as HandleSide) ? (value as HandleSide) : fallback;
}

export type FlowEdgeData = {
  edge: Edge;
  bend?: number;
  count?: number;
  active?: boolean;
  pulse?: EdgePulse | null;
  showBadge?: boolean;
  onBadgeClick?: (edgeId: string) => void;
  [key: string]: unknown;
};

export const nodeStatusLabels: Record<string, string> = {
  pending: '等待',
  running: '执行中',
  waiting_input: '等待回答',
  waiting_review: '待确认',
  handed_off: '已交接',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
  interrupted: '已中断',
};

const ACTIVE_NODE_STATUSES = new Set(['pending', 'running', 'waiting_input', 'waiting_review']);

function nodeActive(status?: string): boolean {
  return !!status && ACTIVE_NODE_STATUSES.has(status);
}

function edgeBends(edges: Edge[]): Map<string, number> {
  const pairs = new Set(edges.map((edge) => `${edge.source}->${edge.target}`));
  const bends = new Map<string, number>();
  for (const edge of edges) {
    if (!pairs.has(`${edge.target}->${edge.source}`)) {
      bends.set(edge.id, 0);
      continue;
    }
    bends.set(edge.id, edge.source < edge.target ? -64 : 64);
  }
  return bends;
}

export function toEditorNodes(organization: Organization): Node<AgentNodeData>[] {
  return organization.nodes.map((node) => ({
    id: node.id,
    type: 'agent',
    position: { x: node.position?.x ?? 0, y: node.position?.y ?? 0 },
    width: node.width ?? 238,
    ...(node.height ? { height: node.height } : {}),
    data: { node },
  }));
}

export function toEditorEdges(organization: Organization): FlowEdge<FlowEdgeData>[] {
  const sourceEdges = organization.edges ?? [];
  const bends = edgeBends(sourceEdges);
  return sourceEdges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    sourceHandle: handleSide(edge.source_handle, 'right'),
    targetHandle: handleSide(edge.target_handle, 'left'),
    type: 'agentEdge',
    data: { edge, bend: bends.get(edge.id) ?? 0, showBadge: false },
    markerEnd: { type: MarkerType.ArrowClosed, color: 'var(--edge)' },
    style: { stroke: 'var(--edge)', strokeWidth: 1.6 },
  }));
}

export function toRunNodes(
  organization: Organization,
  cards: Record<string, AgentCard>,
  visits: NodeRun[],
): Node<AgentNodeData>[] {
  const byNode = new Map<string, NodeRun[]>();
  for (const visit of visits) {
    byNode.set(visit.node_id, [...(byNode.get(visit.node_id) ?? []), visit]);
  }
  return toEditorNodes(organization).map((flowNode) => {
    const list = byNode.get(flowNode.id) ?? [];
    const latest = list.at(-1);
    return {
      ...flowNode,
      data: {
        node: flowNode.data.node,
        card: cards[flowNode.id],
        status: latest?.status,
        attemptCount: latest?.attempt_count,
        visitCount: list.length,
        latestVisitNo: latest?.visit_no ?? 0,
        active: list.some((item) => nodeActive(item.status)),
        readOnly: true,
      },
    };
  });
}

export function toRunEdges(
  organization: Organization,
  visits: NodeRun[],
  handoffs: Handoff[],
  options: {
    pulses?: Record<string, EdgePulse>;
    onBadgeClick?: (edgeId: string) => void;
  } = {},
): FlowEdge<FlowEdgeData>[] {
  const sourceEdges = organization.edges ?? [];
  const bends = edgeBends(sourceEdges);
  const statusByNode = new Map<string, string>();
  for (const visit of visits) statusByNode.set(visit.node_id, visit.status);
  return sourceEdges.map((edge) => {
    const count = handoffs.filter(
      (item) =>
        item.source_node_id === edge.source &&
        item.target_node_id === edge.target &&
        (item.status === 'pending' || item.status === 'consumed'),
    ).length;
    const sourceStatus = statusByNode.get(edge.source);
    const targetStatus = statusByNode.get(edge.target);
    const active =
      !!options.pulses?.[edge.id] ||
      (count > 0 &&
        (sourceStatus === 'handed_off' || sourceStatus === 'running') &&
        targetStatus !== 'canceled');
    const color = active ? 'var(--ink)' : 'var(--edge)';
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: handleSide(edge.source_handle, 'right'),
      targetHandle: handleSide(edge.target_handle, 'left'),
      type: 'agentEdge',
      data: {
        edge,
        bend: bends.get(edge.id) ?? 0,
        count,
        active,
        showBadge: true,
        pulse: options.pulses?.[edge.id] ?? null,
        onBadgeClick: options.onBadgeClick,
      },
      markerEnd: { type: MarkerType.ArrowClosed, color },
      style: { stroke: color, strokeWidth: active ? 2.4 : 1.5 },
    };
  });
}

export function newAgentNode(index: number): AgentNode {
  return {
    id: crypto.randomUUID(),
    profile_id: '',
    name: `Agent ${index + 1}`,
    platform: ORGANIZATION_PLATFORM,
    prompt:
      '你负责完成当前节点的工作。\n需要输入：上游交接摘要与工作区文件\n产出：本节点的最终结果',
    model: '',
    skill_ids: [],
    permission_mode: 'approval',
    allow_questions: false,
    completion_mode: 'confirm',
    position: { x: 120 + index * 280, y: 140 + (index % 2) * 100 },
    width: 238,
  };
}

export function fromFlow(
  nodes: Node<AgentNodeData>[],
  edges: FlowEdge<FlowEdgeData>[],
): { nodes: AgentNode[]; edges: Edge[] } {
  return {
    nodes: nodes.map((flowNode) => ({
      ...flowNode.data.node,
      position: { x: flowNode.position.x, y: flowNode.position.y },
      width: flowNode.width ?? flowNode.data.node.width ?? 238,
      height: flowNode.height ?? flowNode.data.node.height ?? null,
    })),
    edges: edges.map((flowEdge) => ({
      id: flowEdge.id,
      source: flowEdge.source,
      target: flowEdge.target,
      source_handle: handleSide(flowEdge.sourceHandle, 'right'),
      target_handle: handleSide(flowEdge.targetHandle, 'left'),
    })),
  };
}
