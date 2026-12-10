// 渲染画布上的 Agent 节点卡片。
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react';
import { Bot, CircleHelp } from 'lucide-react';
import { nodeStatusLabels, type AgentNodeData } from './model';

export function AgentNodeView({ data, selected }: NodeProps<Node<AgentNodeData>>) {
  const { node, status, attemptCount } = data;
  const skillCount = node.skill_ids?.length ?? 0;
  return (
    <div className={`agent-node ${selected ? 'selected' : ''} ${status ? `status-${status}` : ''}`}>
      <Handle type="target" position={Position.Left} className="agent-handle" />
      <div className="agent-node-icon">
        <Bot size={18} />
      </div>
      <div className="agent-node-body">
        <strong>{node.name}</strong>
        <span>{node.prompt.replace(/\s+/g, ' ').slice(0, 54) || '未填写提示词'}</span>
        <div className="agent-node-meta">
          {status && (
            <span className={`node-chip node-status-chip ${status}`}>
              {nodeStatusLabels[status]}
            </span>
          )}
          {(attemptCount ?? 0) > 1 && <span className="node-chip">{attemptCount} 次尝试</span>}
          {node.allow_questions && (
            <span className="node-chip">
              <CircleHelp size={12} /> 会提问
            </span>
          )}
          <span className="node-chip">{node.platform === 'claude_code' ? 'Claude' : 'Codex'}</span>
          <span className="node-chip">
            {node.permission_mode === 'full_auto' ? '全自动' : '需确认'}
          </span>
          {skillCount > 0 && <span className="node-chip">{skillCount} Skill</span>}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="agent-handle" />
    </div>
  );
}
