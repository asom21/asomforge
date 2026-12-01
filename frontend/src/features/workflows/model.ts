// 在 Workflow JSON 与 React Flow 节点、连线之间转换。
import { MarkerType, type Edge as FlowEdge, type Node } from '@xyflow/react';
import type { AgentNode, Edge, HandoffContract, Workflow } from '../../api/workflows';

export type AgentNodeData = { node: AgentNode; [key: string]: unknown };
export type FlowEdgeData = { contract: HandoffContract; [key: string]: unknown };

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

export function newAgentNode(modelId: string, index: number): AgentNode {
  return {
    id: crypto.randomUUID(),
    name: `Agent ${index + 1}`,
    description: '',
    prompt: '你负责完成当前节点的工作，并把结果整理为最终产物。',
    model_id: modelId,
    skill_ids: [],
    mcp_ids: [],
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
