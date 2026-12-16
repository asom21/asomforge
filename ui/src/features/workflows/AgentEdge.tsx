// 绘制支持成环并行曲线、交接计数徽标和流动光点的协作连线。
import { BaseEdge, EdgeLabelRenderer, type Edge, type EdgeProps } from '@xyflow/react';
import type { FlowEdgeData } from './model';

function edgePath(sx: number, sy: number, tx: number, ty: number, bend: number): string {
  const dx = tx - sx;
  const dy = ty - sy;
  const length = Math.hypot(dx, dy) || 1;
  const nx = -dy / length;
  const ny = dx / length;
  const c1x = sx + dx * 0.35 + nx * bend;
  const c1y = sy + dy * 0.35 + ny * bend;
  const c2x = sx + dx * 0.65 + nx * bend;
  const c2y = sy + dy * 0.65 + ny * bend;
  return `M ${sx} ${sy} C ${c1x} ${c1y} ${c2x} ${c2y} ${tx} ${ty}`;
}

function midpoint(sx: number, sy: number, tx: number, ty: number, bend: number) {
  const dx = tx - sx;
  const dy = ty - sy;
  const length = Math.hypot(dx, dy) || 1;
  const nx = -dy / length;
  const ny = dx / length;
  return {
    x: (sx + tx) / 2 + nx * bend * 0.75,
    y: (sy + ty) / 2 + ny * bend * 0.75,
  };
}

export function AgentEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  style,
  markerEnd,
  data,
}: EdgeProps<Edge<FlowEdgeData>>) {
  const bend = data?.bend ?? 0;
  const path = edgePath(sourceX, sourceY, targetX, targetY, bend);
  const label = midpoint(sourceX, sourceY, targetX, targetY, bend);
  const pulse = data?.pulse ?? null;
  const gradientId = `travel-${id}`;
  return (
    <g className={`agent-edge ${data?.active ? 'active' : ''}`}>
      <BaseEdge id={id} path={path} style={style} markerEnd={markerEnd} />
      {pulse && (
        <>
          <defs>
            <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="0%">
              <stop offset="0%" stopColor={pulse.from} />
              <stop offset="100%" stopColor={pulse.to} />
            </linearGradient>
          </defs>
          <g key={pulse.id} className="edge-traveler">
            <circle r="5.5" fill={`url(#${gradientId})`} stroke="#ffffff" strokeWidth="1.5">
              <animateMotion dur="1.15s" path={path} fill="freeze" />
            </circle>
          </g>
        </>
      )}
      {data?.showBadge !== false && (data?.count ?? 0) > 0 && (
        <EdgeLabelRenderer>
          <button
            type="button"
            className={`edge-badge nodrag nopan ${data?.active ? 'active' : ''}`}
            style={{
              transform: `translate(-50%, -50%) translate(${label.x}px, ${label.y}px)`,
            }}
            onClick={(event) => {
              event.stopPropagation();
              data?.onBadgeClick?.(id);
            }}
            title="查看这条边的交接记录"
          >
            ×{data?.count}
          </button>
        </EdgeLabelRenderer>
      )}
    </g>
  );
}
