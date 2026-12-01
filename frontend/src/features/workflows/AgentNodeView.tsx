// 渲染画布上的 Agent 节点卡片。
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react';
import { Bot, CircleHelp, Wrench } from 'lucide-react';
import type { AgentNodeData } from './model';

export function AgentNodeView({ data, selected }: NodeProps<Node<AgentNodeData>>) {
  const { node } = data;
  const skillCount = node.skill_ids?.length ?? 0;
  const mcpCount = node.mcp_ids?.length ?? 0;
  return (
    <div className={`agent-node ${selected ? 'selected' : ''}`}>
      <Handle type="target" position={Position.Left} className="agent-handle" />
      <div className="agent-node-icon">
        <Bot size={18} />
      </div>
      <div className="agent-node-body">
        <strong>{node.name}</strong>
        <span>{node.prompt.replace(/\s+/g, ' ').slice(0, 54) || '未填写提示词'}</span>
        <div className="agent-node-meta">
          {node.allow_questions && (
            <span className="node-chip">
              <CircleHelp size={12} /> 会提问
            </span>
          )}
          {skillCount > 0 && <span className="node-chip">{skillCount} Skill</span>}
          {mcpCount > 0 && (
            <span className="node-chip">
              <Wrench size={12} /> {mcpCount} MCP
            </span>
          )}
        </div>
      </div>
      <Handle type="source" position={Position.Right} className="agent-handle" />
    </div>
  );
}
