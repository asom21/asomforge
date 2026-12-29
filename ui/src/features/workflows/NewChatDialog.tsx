// 选择 Agent 配置并在当前工作区创建一段独立对话。
import { useState, type FormEvent } from 'react';
import { MessageSquarePlus, X } from 'lucide-react';
import type { AgentProfile } from '../../api/agents';
import { chatsApi, type Conversation } from '../../api/chats';
import { errorMessage } from '../../api/client';
import { Modal } from '../../components/Modal';
import { platformNames } from '../configuration/catalog';

export function NewChatDialog({
  agents,
  workspaceId,
  onCreated,
  onClose,
}: {
  agents: AgentProfile[];
  workspaceId: string;
  onCreated: (conversation: Conversation) => void;
  onClose: () => void;
}) {
  const [agentId, setAgentId] = useState(agents[0]?.id ?? '');
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!agentId) {
      setError('请先在 Agent 配置中创建一个角色');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const conversation = await chatsApi.create({
        workspace_id: workspaceId,
        agent_profile_id: agentId,
        title: title.trim(),
      });
      onCreated(conversation);
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  return (
    <Modal onClose={onClose} label="新建对话">
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">独立对话</p>
            <h2>与一个 Agent 持续聊天</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={20} />
          </button>
        </header>
        <div className="dialog-body">
          <label className="wf-field">
            <span>Agent 配置</span>
            <select
              value={agentId}
              disabled={!agents.length}
              onChange={(event) => setAgentId(event.target.value)}
            >
              {agents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name} · {platformNames[agent.platform]}
                </option>
              ))}
            </select>
            {!agents.length && <small>还没有 Agent 配置，请先在配置中心或组织页创建角色。</small>}
          </label>
          <label className="wf-field">
            <span>对话标题（可选）</span>
            <input
              value={title}
              maxLength={120}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="留空则使用 Agent 名称"
            />
          </label>
          <p className="muted">
            对话在当前工作区目录中直接执行，不创建 worktree；消息线程会持续保存。
          </p>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">独立对话不归属 Run，与组织实例运行互不影响</span>
          <div>
            <button type="button" onClick={onClose} disabled={busy}>
              取消
            </button>
            <button type="submit" className="primary" disabled={busy || !agents.length}>
              <MessageSquarePlus size={15} />
              {busy ? '创建中…' : '开始对话'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
