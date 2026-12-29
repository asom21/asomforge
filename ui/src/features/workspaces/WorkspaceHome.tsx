// 展示工作区概览：组织实例、运行记录与独立对话入口。
import {
  Bot,
  Clock,
  FolderOpen,
  MessageSquarePlus,
  MessageSquareText,
  Plus,
  Settings2,
  Trash2,
  Users,
} from 'lucide-react';
import type { Conversation as ChatThread } from '../../api/chats';
import type { OrganizationInstance } from '../../api/instances';
import type { Organization } from '../../api/organizations';
import type { RunSummary } from '../../api/runs';
import type { Workspace } from '../../api/workspaces';
import { AgentAvatar, agentSeed } from '../../components/AgentAvatar';
import { formatTime } from '../../format';
import { isBusyStatus, statusLabel } from '../runs/status';

export function WorkspaceHome({
  workspace,
  instances,
  organizations,
  runs,
  chats,
  loading,
  onOpenInstance,
  onInstall,
  onOpenRun,
  onOpenChat,
  onNewChat,
  onEditWorkspace,
  onDeleteWorkspace,
}: {
  workspace: Workspace;
  instances: OrganizationInstance[];
  organizations: Organization[];
  runs: RunSummary[];
  chats: ChatThread[];
  loading: boolean;
  onOpenInstance: (instance: OrganizationInstance) => void;
  onInstall: () => void;
  onOpenRun: (run: RunSummary) => void;
  onOpenChat: (chat: ChatThread) => void;
  onNewChat: () => void;
  onEditWorkspace: () => void;
  onDeleteWorkspace: () => void;
}) {
  const isDefault = workspace.kind === 'scratch';
  const orgName = (id: string) => organizations.find((item) => item.id === id)?.name ?? '组织';
  const busyInstances = new Set(
    runs.filter((run) => isBusyStatus(run.status)).map((run) => run.instance_id),
  );
  const recentRuns = runs.slice(0, 8);

  return (
    <section className="page-frame workspace-home">
      <header className="page-header">
        <div className="project-heading">
          <p className="eyebrow">工作区</p>
          <div className="project-title-row">
            <h1>{workspace.name}</h1>
            <span className={`workspace-kind ${workspace.kind}`}>
              {isDefault ? '默认' : '本地项目'}
            </span>
          </div>
          <p className="project-path">
            <FolderOpen size={14} />
            {workspace.root_path}
          </p>
        </div>
        <div className="project-actions">
          {!isDefault && (
            <button type="button" onClick={onEditWorkspace}>
              <Settings2 size={15} />
              工作区设置
            </button>
          )}
          {!isDefault && (
            <button
              type="button"
              className="icon-button danger-icon"
              aria-label="删除工作区"
              title="删除工作区"
              onClick={onDeleteWorkspace}
            >
              <Trash2 size={16} />
            </button>
          )}
          <button type="button" onClick={onNewChat}>
            <MessageSquarePlus size={16} />
            新建对话
          </button>
          <button type="button" className="primary" onClick={onInstall}>
            <Plus size={16} />
            安装组织
          </button>
        </div>
      </header>

      <section className="project-panel">
        <div className="panel-heading">
          <div>
            <h2>组织实例</h2>
            <p>同一工作区里每个组织实例独占 worktree、持久会话和同一时间的单个任务</p>
          </div>
          <small>{instances.length} 个实例</small>
        </div>
        <div className="instance-grid">
          {instances.map((instance) => {
            const busy = busyInstances.has(instance.id);
            const template = organizations.find((item) => item.id === instance.organization_id);
            const nodes = instance.organization_snapshot?.nodes ?? template?.nodes ?? [];
            const outdated = !!template && template.revision > instance.organization_revision;
            return (
              <button
                key={instance.id}
                type="button"
                className="instance-card"
                onClick={() => onOpenInstance(instance)}
              >
                <div className="instance-card-head">
                  <span className="instance-icon">
                    <Users size={17} />
                  </span>
                  <div>
                    <strong>{instance.name}</strong>
                    <small>
                      {orgName(instance.organization_id)} · r{instance.organization_revision}
                      {outdated ? ' · 有新版本' : ''}
                    </small>
                  </div>
                  <span className={`status-pill ${busy ? 'running' : 'succeeded'}`}>
                    {busy ? '任务进行中' : '空闲'}
                  </span>
                </div>
                <div className="instance-members">
                  {nodes.slice(0, 7).map((node) => (
                    <span key={node.id} title={node.name}>
                      <AgentAvatar seed={agentSeed(node)} name={node.name} size={28} />
                    </span>
                  ))}
                  <em>{nodes.length} 位成员</em>
                </div>
                <span className="instance-worktree">
                  {instance.worktree_kind === 'worktree'
                    ? `分支 ${instance.worktree_branch}`
                    : '非 git 目录 · 共享工作目录'}
                </span>
              </button>
            );
          })}
          {!instances.length && !loading && (
            <div className="panel-empty">
              <p>还没有组织实例。</p>
              <small>点击右上角「安装组织」，把全局组织模板安装到这个工作区。</small>
            </div>
          )}
        </div>
      </section>

      <div className="project-grid">
        <section className="project-panel">
          <div className="panel-heading">
            <div>
              <h2>最近运行</h2>
              <p>工作区中各组织实例执行过的任务</p>
            </div>
            <small>{runs.length} 条记录</small>
          </div>
          <div className="project-run-list">
            {recentRuns.map((run) => (
              <button
                key={run.id}
                type="button"
                className="project-run-row"
                onClick={() => onOpenRun(run)}
              >
                <i className={`run-dot ${run.status}`} />
                <span className="project-run-title">{run.title}</span>
                <span className="status-pill">{statusLabel(run.status)}</span>
                <small>{formatTime(run.created_at)}</small>
              </button>
            ))}
            {!recentRuns.length && (
              <div className="panel-empty">
                <p>还没有运行记录。</p>
                <small>打开一个组织实例并输入任务开始第一次运行。</small>
              </div>
            )}
          </div>
        </section>
        <section className="project-panel">
          <div className="panel-heading">
            <div>
              <h2>独立对话</h2>
              <p>直接在工作区根目录与 Agent 聊天，不归属任何 Run</p>
            </div>
            <button type="button" className="text-button" onClick={onNewChat}>
              <Bot size={15} /> 新建
            </button>
          </div>
          <div className="project-run-list">
            {chats.slice(0, 8).map((chat) => (
              <button
                key={chat.id}
                type="button"
                className="project-run-row chat-row"
                onClick={() => onOpenChat(chat)}
              >
                <MessageSquareText size={15} />
                <span className="project-run-title">{chat.title}</span>
                <span className="conversation-agent">{chat.agent_name || 'Agent'}</span>
                {chat.status && (
                  <span className={`status-pill ${chat.status}`}>{statusLabel(chat.status)}</span>
                )}
                <small>{chat.message_count} 条</small>
              </button>
            ))}
            {!chats.length && (
              <div className="panel-empty">
                <p>还没有独立对话。</p>
                <small>新建对话后，消息线程会持久保存。</small>
              </div>
            )}
          </div>
        </section>
      </div>
      <p className="workspace-hint">
        <Clock size={13} /> 组织实例的任务可以来自手动启动、定时任务或本机
        Webhook；实例忙碌时不会并发启动第二个任务。
      </p>
    </section>
  );
}
