// 组合 React Flow 画布、背景、缩放、全屏切换和节点类型。
import { useEffect, useRef, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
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
import { Maximize2, Minimize2, Minus, Plus } from 'lucide-react';
import { AgentEdge } from './AgentEdge';
import { AgentNodeView } from './AgentNodeView';
import type { AgentNodeData, FlowEdgeData } from './model';

const nodeTypes = { agent: AgentNodeView };
const edgeTypes = { agentEdge: AgentEdge };

function CanvasControls({
  fullscreen,
  onToggleFullscreen,
}: {
  fullscreen: boolean;
  onToggleFullscreen: () => void;
}) {
  const { zoomIn, zoomOut, fitView } = useReactFlow();

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => void fitView({ padding: 0.25 }));
    return () => window.cancelAnimationFrame(frame);
  }, [fullscreen, fitView]);

  const fullscreenLabel = fullscreen ? '退出全屏' : '全屏画布';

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
        aria-label={fullscreenLabel}
        title={fullscreen ? '退出全屏 (Esc)' : fullscreenLabel}
        onClick={onToggleFullscreen}
      >
        {fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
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
  onReady,
  readOnly = false,
}: {
  nodes: Node<AgentNodeData>[];
  edges: Edge<FlowEdgeData>[];
  onNodesChange: OnNodesChange<Node<AgentNodeData>>;
  onEdgesChange: OnEdgesChange<Edge<FlowEdgeData>>;
  onConnect: (connection: Connection) => void;
  onSelectNode: (id: string | null) => void;
  onSelectEdge: (id: string | null) => void;
  onReady?: (getCenter: () => { x: number; y: number } | null) => void;
  readOnly?: boolean;
}) {
  const shellRef = useRef<HTMLDivElement>(null);
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    const host = shellRef.current?.closest<HTMLElement>('.flow-stage');
    if (!host) return;
    host.classList.toggle('canvas-fullscreen', fullscreen);
    return () => host.classList.remove('canvas-fullscreen');
  }, [fullscreen]);

  useEffect(() => {
    if (!fullscreen) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !document.querySelector('dialog[open]')) {
        setFullscreen(false);
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [fullscreen]);

  return (
    <div ref={shellRef} className="flow-canvas-shell">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        connectionMode={ConnectionMode.Loose}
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
        onInit={(instance) => {
          onReady?.(() => {
            const rect = shellRef.current?.getBoundingClientRect();
            if (!rect) return null;
            return instance.screenToFlowPosition(
              { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 },
              { snapToGrid: false },
            );
          });
        }}
        defaultEdgeOptions={{
          type: 'agentEdge',
          animated: false,
          style: { stroke: 'var(--edge)', strokeWidth: 1.6 },
        }}
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} color="var(--line)" />
        <CanvasControls
          fullscreen={fullscreen}
          onToggleFullscreen={() => setFullscreen((current) => !current)}
        />
        <MiniMap
          pannable
          zoomable
          nodeColor="var(--accent-soft)"
          maskColor="var(--hover)"
          style={{ background: 'var(--surface)' }}
        />
      </ReactFlow>
    </div>
  );
}
