// 展示项目工作区概览、运行记录、对话和可复用流程模板。
import {
  Clock,
  FolderOpen,
  MessageSquarePlus,
  MessageSquareText,
  Play,
  Plus,
  Settings2,
  Trash2,
  Workflow as WorkflowIcon,
} from 'lucide-react';
import type { Conversation as ChatThread } from '../../api/chats';
import type { Conversation, RunSummary, Workflow } from '../../api/workflows';
import type { Workspace } from '../../api/workspaces';
import { statusLabel } from '../runs/status';

export function ProjectHome({
  workspace,
  workflows,
  runs,
  conversations,
  chats,
  loading,
  onOpenRun,
  onOpenConversation,
  onOpenChat,
  onNewChat,
  onOpenFlow,
  onCreateFlow,
  onOpenTriggers,
  onEditWorkspace,
  onDeleteWorkspace,
}: {
  workspace: Workspace;
  workflows: Workflow[];
  runs: RunSummary[];
  conversations: Conversation[];
  chats: ChatThread[];
  loading: boolean;
  onOpenRun: (runId: string) => void;
  onOpenConversation: (conversation: Conversation) => void;
  onOpenChat: (conversation: ChatThread) => void;
  onNewChat: () => void;
  onOpenFlow: (workflowId: string, runNow: boolean) => void;
  onCreateFlow: () => void;
  onOpenTriggers: () => void;
  onEditWorkspace: () => void;
  onDeleteWorkspace: () => void;
}) {
  const isDefault = workspace.kind === 'scratch';
  const recentRuns = runs.slice(0, 12);

  return (
    <section className="project-home">
      <header className="project-hero">
        <div className="project-heading">
          <p className="eyebrow">项目工作区</p>
          <div className="project-title-row">
            <h1>{workspace.name}</h1>
            <span className={`workspace-kind ${workspace.kind}`}>
              {isDefault ? '默认' : '本地项目'}
            </span>
          </div>
          <p className="project-path">
            <FolderOpen size={14} />
            {workspace.root_path}
            <span>{workspace.mode === 'worktree' ? 'worktree 隔离' : '共享目录'}</span>
          </p>
        </div>
        <div className="project-actions">
          <button type="button" onClick={onOpenTriggers}>
            <Clock size={15} />
            定时任务
          </button>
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
          <button type="button" onClick={onCreateFlow}>
            <Plus size={16} />
            新建流程模板
          </button>
          <button type="button" className="primary" onClick={onNewChat}>
            <MessageSquarePlus size={16} />
            新建对话
          </button>
        </div>
      </header>

      <div className="project-grid">
        <section className="project-panel">
          <div className="panel-heading">
            <div>
              <h2>最近运行</h2>
              <p>在这个工作区中执行过的任务</p>
            </div>
            <small>{runs.length} 条记录</small>
          </div>
          <div className="project-run-list">
            {recentRuns.map((run) => (
              <button
                key={run.id}
                type="button"
                className="project-run-row"
                onClick={() => onOpenRun(run.id)}
              >
                <i className={`run-dot ${run.status}`} />
                <span className="project-run-title">{run.title}</span>
                <span className={`status-pill ${run.status}`}>{statusLabel(run.status)}</span>
                <small>{new Date(run.created_at).toLocaleString('zh-CN')}</small>
              </button>
            ))}
            {!recentRuns.length && (
              <div className="panel-empty">
                <p>还没有运行记录。</p>
                <small>从右侧模板启动一次任务，运行会显示在这里。</small>
              </div>
            )}
          </div>
        </section>

        <section className="project-panel">
          <div className="panel-heading">
            <div>
              <h2>流程模板</h2>
              <p>全局模板可以在任意工作区复用</p>
            </div>
            <small>{workflows.length} 个模板</small>
          </div>
          <div className="template-grid">
            {workflows.map((workflow) => (
              <article key={workflow.id} className="template-card">
                <div className="template-icon">
                  <WorkflowIcon size={18} />
                </div>
                <div className="template-body">
                  <strong>{workflow.name}</strong>
                  <p>{workflow.description || '还没有填写说明'}</p>
                  <small>
                    r{workflow.revision} · {workflow.nodes.length} 个节点
                  </small>
                </div>
                <div className="template-actions">
                  <button type="button" onClick={() => onOpenFlow(workflow.id, false)}>
                    打开
                  </button>
                  <button
                    type="button"
                    className="primary"
                    onClick={() => onOpenFlow(workflow.id, true)}
                  >
                    <Play size={14} />
                    运行
                  </button>
                </div>
              </article>
            ))}
            {!workflows.length && !loading && (
              <div className="panel-empty">
                <p>还没有流程模板。</p>
                <small>创建一条链路后，就可以在这个工作区运行。</small>
              </div>
            )}
          </div>
        </section>
      </div>
      <section className="project-panel project-thread-panel">
        <div className="panel-heading">
          <div>
            <h2>对话</h2>
            <p>独立对话与节点线程分开记录；节点线程可被下一次运行显式沿用</p>
          </div>
          <small>
            {chats.length} 段对话 · {conversations.length} 个节点线程
          </small>
        </div>
        <div className="project-run-list">
          {chats.map((chat) => (
            <button
              key={chat.id}
              type="button"
              className="project-run-row chat-row"
              onClick={() => onOpenChat(chat)}
            >
              <MessageSquareText size={15} />
              <span className="project-run-title">{chat.title}</span>
              <span className="conversation-agent">
                {chat.agent_name || chat.agent_profile_id || 'Agent'}
              </span>
              {chat.status && (
                <span className={`status-pill ${chat.status}`}>{statusLabel(chat.status)}</span>
              )}
              <small>{chat.message_count} 条消息</small>
            </button>
          ))}
          {!!conversations.length && <div className="sidebar-group-label">节点线程</div>}
          {conversations.slice(0, 8).map((conversation) => (
            <button
              key={conversation.id}
              type="button"
              className="project-run-row"
              disabled={!conversation.last_run_id}
              onClick={() => onOpenConversation(conversation)}
            >
              <MessageSquareText size={15} />
              <span className="project-run-title">{conversation.title}</span>
              <span className="conversation-agent">
                {conversation.agent_name || conversation.agent_profile_id || '节点对话'}
              </span>
              <small>{conversation.message_count} 条消息</small>
            </button>
          ))}
          {!chats.length && !conversations.length && (
            <div className="panel-empty">
              <p>还没有对话。</p>
              <small>新建一段对话与 Agent 持续聊天，或运行流程后查看每个节点自己的线程。</small>
            </div>
          )}
          {!chats.length && !!conversations.length && (
            <div className="panel-empty compact-empty">
              <small>还没有独立对话；点击右上角「新建对话」与 Agent 持续聊天。</small>
            </div>
          )}
        </div>
      </section>
    </section>
  );
}
