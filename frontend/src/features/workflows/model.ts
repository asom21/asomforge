// 在 Workflow JSON 与 React Flow 节点、连线之间转换。
import { MarkerType, type Edge as FlowEdge, type Node } from '@xyflow/react';
import type { AgentNode, Edge, HandoffContract, NodeRun, Workflow } from '../../api/workflows';

export type AgentNodeData = {
  node: AgentNode;
  status?: NodeRun['status'];
  attemptCount?: number;
  [key: string]: unknown;
};
export type FlowEdgeData = { contract: HandoffContract; [key: string]: unknown };

export const nodeStatusLabels: Record<string, string> = {
  pending: '等待',
  ready: '就绪',
  running: '执行中',
  waiting_input: '等待回答',
  interrupted: '已中断',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
};

const edgeStatusColors: Partial<Record<NodeRun['status'], string>> = {
  succeeded: 'var(--success)',
  failed: 'var(--danger)',
  waiting_input: 'var(--warning)',
  interrupted: 'var(--warning)',
};

function edgeColor(status?: NodeRun['status']): string {
  return (status && edgeStatusColors[status]) || 'var(--accent)';
}

export function defaultContract(): HandoffContract {
  return { format: 'text', json_schema: null };
}

export function toFlowNodes(workflow: Workflow): Node<AgentNodeData>[] {
  return workflow.nodes.map((node) => ({
    id: node.id,
    type: 'agent',
    position: {
      x: node.position?.x ?? 0,
      y: node.position?.y ?? 0,
    },
    data: { node },
  }));
}

export function toFlowEdges(workflow: Workflow): FlowEdge<FlowEdgeData>[] {
  return (workflow.edges ?? []).map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    type: 'smoothstep',
    label: (edge.contract ?? defaultContract()).format,
    data: { contract: edge.contract ?? defaultContract() },
    markerEnd: { type: MarkerType.ArrowClosed, color: 'var(--accent)' },
    style: { stroke: 'var(--accent)' },
  }));
}

export function toRunNodes(workflow: Workflow, nodeRuns: NodeRun[]): Node<AgentNodeData>[] {
  const byNode = new Map(nodeRuns.map((item) => [item.node_id, item]));
  return toFlowNodes(workflow).map((flowNode) => {
    const run = byNode.get(flowNode.id);
    return {
      ...flowNode,
      data: {
        node: flowNode.data.node,
        status: run?.status,
        attemptCount: run?.attempt_count,
      },
    };
  });
}

export function toRunEdges(workflow: Workflow, nodeRuns: NodeRun[]): FlowEdge<FlowEdgeData>[] {
  const byNode = new Map(nodeRuns.map((item) => [item.node_id, item]));
  return toFlowEdges(workflow).map((flowEdge) => {
    const color = edgeColor(byNode.get(flowEdge.target)?.status);
    return {
      ...flowEdge,
      markerEnd: { type: MarkerType.ArrowClosed, color },
      style: { stroke: color },
    };
  });
}

export function newAgentNode(index: number): AgentNode {
  return {
    id: crypto.randomUUID(),
    name: `Agent ${index + 1}`,
    platform: 'codex',
    prompt: '你负责完成当前节点的工作，并把结果整理为最终产物。',
    model: '',
    skill_ids: [],
    permission_mode: 'approval',
    allow_questions: false,
    position: { x: 120 + index * 300, y: 140 + (index % 2) * 80 },
  };
}

export function fromFlow(
  nodes: Node<AgentNodeData>[],
  edges: FlowEdge<FlowEdgeData>[],
): { nodes: AgentNode[]; edges: Edge[] } {
  return {
    nodes: nodes.map((flowNode) => ({
      ...flowNode.data.node,
      position: {
        x: flowNode.position.x,
        y: flowNode.position.y,
      },
    })),
    edges: edges.map((flowEdge) => ({
      id: flowEdge.id,
      source: flowEdge.source,
      target: flowEdge.target,
      contract: flowEdge.data?.contract ?? defaultContract(),
    })),
  };
}
