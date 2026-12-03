// 组合 React Flow 画布、背景、缩放和节点类型。
import {
  Background,
  BackgroundVariant,
  MiniMap,
  Panel,
  ReactFlow,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
  type OnEdgesChange,
  type OnNodesChange,
} from '@xyflow/react';
import { Maximize2, Minus, Plus } from 'lucide-react';
import { AgentNodeView } from './AgentNodeView';
import type { AgentNodeData, FlowEdgeData } from './model';

const nodeTypes = { agent: AgentNodeView };

function CanvasControls() {
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  return (
    <Panel position="bottom-left" className="canvas-controls">
      <button type="button" aria-label="放大" title="放大" onClick={() => void zoomIn()}>
        <Plus size={14} />
      </button>
      <button type="button" aria-label="缩小" title="缩小" onClick={() => void zoomOut()}>
        <Minus size={14} />
      </button>
      <button
        type="button"
        aria-label="适应画布"
        title="适应画布"
        onClick={() => void fitView({ padding: 0.25 })}
      >
        <Maximize2 size={14} />
      </button>
    </Panel>
  );
}

export function FlowCanvas({
  nodes,
  edges,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onSelectNode,
  onSelectEdge,
  readOnly = false,
}: {
  nodes: Node<AgentNodeData>[];
  edges: Edge<FlowEdgeData>[];
  onNodesChange: OnNodesChange<Node<AgentNodeData>>;
  onEdgesChange: OnEdgesChange<Edge<FlowEdgeData>>;
  onConnect: (connection: Connection) => void;
  onSelectNode: (id: string | null) => void;
  onSelectEdge: (id: string | null) => void;
  readOnly?: boolean;
}) {
  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      onConnect={readOnly ? undefined : onConnect}
      onNodeClick={(_, node) => onSelectNode(node.id)}
      onEdgeClick={(_, edge) => onSelectEdge(edge.id)}
      nodesDraggable={!readOnly}
      nodesConnectable={!readOnly}
      onPaneClick={() => {
        onSelectNode(null);
        onSelectEdge(null);
      }}
      fitView
      minZoom={0.25}
      maxZoom={1.8}
      snapToGrid
      snapGrid={[16, 16]}
      deleteKeyCode={null}
      proOptions={{ hideAttribution: true }}
      defaultEdgeOptions={{
        type: 'smoothstep',
        animated: false,
        style: { stroke: 'var(--accent)', strokeWidth: 1.6 },
      }}
    >
      <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--line)" />
      <CanvasControls />
      <MiniMap
        pannable
        zoomable
        nodeColor="var(--accent-soft)"
        maskColor="var(--canvas)"
        style={{ background: 'var(--surface)' }}
      />
    </ReactFlow>
  );
}
