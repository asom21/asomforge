// 渲染画布上的 Agent 成员卡片，展示渐变头像、角色、运行状态与缩放控制。
import { Handle, NodeResizeControl, Position, type Node, type NodeProps } from '@xyflow/react';
import { platformNames } from '../configuration/catalog';
import { AgentAvatar, agentSeed } from '../../components/AgentAvatar';
import { nodeStatusLabels, type AgentNodeData } from './model';

const handleSides = [
  { id: 'top', position: Position.Top },
  { id: 'right', position: Position.Right },
  { id: 'bottom', position: Position.Bottom },
  { id: 'left', position: Position.Left },
] as const;

export function AgentNodeView({ data, selected }: NodeProps<Node<AgentNodeData>>) {
  const { node, card, status, visitCount = 0, latestVisitNo = 0, active, readOnly = false } = data;
  const seed = agentSeed(node);
  const description =
    card?.summary || node.prompt.replace(/\s+/g, ' ').slice(0, 46) || '未填写说明';
  const running = status === 'running';
  return (
    <div
      className={[
        'agent-node',
        selected ? 'selected' : '',
        status ? `status-${status}` : '',
        active ? 'is-active' : '',
        running ? 'is-running' : '',
      ]
        .filter(Boolean)
        .join(' ')}
      title={card?.handoff_hint || description}
    >
      {!readOnly && (
        <NodeResizeControl
          className="agent-resize-control"
          position="bottom-right"
          minWidth={160}
          minHeight={96}
          maxWidth={720}
          maxHeight={520}
        >
          <span
            className="agent-resize-grip"
            title="拖动调整大小"
            aria-label="拖动调整大小"
            onClick={(event) => event.stopPropagation()}
          />
        </NodeResizeControl>
      )}
      <span className="agent-node-glow" aria-hidden="true" />
      {handleSides.map((handle) => (
        <Handle
          key={handle.id}
          id={handle.id}
          type="source"
          position={handle.position}
          className="agent-handle"
        />
      ))}
      <div className="agent-node-content">
        <div className="agent-node-head">
          <AgentAvatar seed={seed} name={card?.role || node.name} size={44} />
          <div className="agent-node-body">
            <strong>{node.name}</strong>
            <span>{description}</span>
          </div>
          {visitCount > 1 && (
            <span className="visit-badge" title={`本运行已激活 ${visitCount} 次`}>
              ×{visitCount}
            </span>
          )}
        </div>
        <div className="agent-node-meta">
          {status ? (
            <span className={`node-status-chip ${status}`}>
              <i className="status-dot" />
              {nodeStatusLabels[status] ?? status}
            </span>
          ) : (
            <span className="node-status-chip idle">
              <i className="status-dot" />
              {node.profile_id ? '引用配置' : '内联配置'}
            </span>
          )}
          {latestVisitNo > 1 && <span className="node-chip">第 {latestVisitNo} 次</span>}
          <span className="node-chip">{platformNames[node.platform]}</span>
          {node.completion_mode === 'confirm' && <span className="node-chip">需验收</span>}
        </div>
      </div>
    </div>
  );
}
