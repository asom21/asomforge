// 组织项目工作区、全局流程模板和运行详情之间的切换。
import { useCallback, useEffect, useState } from 'react';
import {
  Bot,
  FolderOpen,
  FolderTree,
  Inbox as InboxIcon,
  Plus,
  SlidersHorizontal,
  Sparkles,
  Workflow as WorkflowIcon,
} from 'lucide-react';
import { agentsApi, type AgentProfile } from '../../api/agents';
import { chatsApi, type Conversation as ChatThread } from '../../api/chats';
import { inboxApi, type InboxItem } from '../../api/inbox';
import { errorMessage } from '../../api/client';
import {
  runsApi,
  workflowsApi,
  type Conversation,
  type Run,
  type RunSummary,
  type Workflow,
} from '../../api/workflows';
import { workspacesApi, type Workspace as WorkspaceRecord } from '../../api/workspaces';
import { ThemeToggle } from '../../app/ThemeToggle';
import { AgentProfilesDialog } from './AgentProfilesDialog';
import { ChatPage } from './ChatPage';
import { FlowPage } from './FlowPage';
import { InboxDialog } from './InboxDialog';
import { NewChatDialog } from './NewChatDialog';
import { ProjectHome } from './ProjectHome';
import { TriggersDialog } from './TriggersDialog';
import { WorkspaceDialog } from './WorkspaceDialog';
import { RunCanvas } from '../runs/RunCanvas';
import { isActiveStatus, statusLabel } from '../runs/status';
import { newAgentNode } from './model';

type WorkspaceDialogState =
  { mode: 'create' } | { mode: 'edit'; workspace: WorkspaceRecord } | null;

export function Workspace({ onOpenConfiguration }: { onOpenConfiguration: () => void }) {
  const [workspaces, setWorkspaces] = useState<WorkspaceRecord[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [agents, setAgents] = useState<AgentProfile[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [chats, setChats] = useState<ChatThread[]>([]);
  const [inbox, setInbox] = useState<InboxItem[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('workspace'),
  );
  const [selectedFlowId, setSelectedFlowId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('flow'),
  );
  const [selectedRunId, setSelectedRunId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('run'),
  );
  const [selectedChatId, setSelectedChatId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('chat'),
  );
  const [runOnOpen, setRunOnOpen] = useState(false);
  const [workspaceDialog, setWorkspaceDialog] = useState<WorkspaceDialogState>(null);
  const [agentsOpen, setAgentsOpen] = useState(false);
  const [inboxOpen, setInboxOpen] = useState(false);
  const [triggersOpen, setTriggersOpen] = useState(false);
  const [newChatOpen, setNewChatOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [
        nextWorkspaces,
        nextWorkflows,
        nextAgents,
        nextRuns,
        nextConversations,
        nextChats,
        nextInbox,
      ] = await Promise.all([
        workspacesApi.list(signal),
        workflowsApi.list(signal),
        agentsApi.list(signal),
        runsApi.list({}, signal),
        runsApi.listConversations({}, signal),
        chatsApi.list(undefined, signal),
        inboxApi.list(undefined, signal),
      ]);
      setWorkspaces(nextWorkspaces);
      setWorkflows(nextWorkflows);
      setAgents(nextAgents);
      setRuns(nextRuns);
      setConversations(nextConversations);
      setChats(nextChats);
      setInbox(nextInbox);
      setError('');
    } catch (reason) {
      if (!signal?.aborted) setError(errorMessage(reason));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const hasActiveRuns = runs.some((run) => isActiveStatus(run.status));
  const hasActiveChats = chats.some(
    (chat) => chat.status === 'running' || chat.status === 'waiting_input',
  );

  useEffect(() => {
    if (!hasActiveRuns && !hasActiveChats) return;
    const timer = window.setInterval(() => void load(), 3000);
    return () => window.clearInterval(timer);
  }, [hasActiveRuns, hasActiveChats, load]);

  useEffect(() => {
    if (!workspaces.length) return;
    setSelectedWorkspaceId((current) => {
      if (current && workspaces.some((workspace) => workspace.id === current)) return current;
      return workspaces.find((workspace) => workspace.kind === 'scratch')?.id ?? workspaces[0].id;
    });
  }, [workspaces]);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (selectedWorkspaceId) url.searchParams.set('workspace', selectedWorkspaceId);
    else url.searchParams.delete('workspace');
    if (selectedFlowId) url.searchParams.set('flow', selectedFlowId);
    else url.searchParams.delete('flow');
    if (selectedRunId) url.searchParams.set('run', selectedRunId);
    else url.searchParams.delete('run');
    if (selectedChatId) url.searchParams.set('chat', selectedChatId);
    else url.searchParams.delete('chat');
    window.history.replaceState(null, '', url);
  }, [selectedWorkspaceId, selectedFlowId, selectedRunId, selectedChatId]);

  const selectedWorkspace =
    workspaces.find((workspace) => workspace.id === selectedWorkspaceId) ?? null;
  const selectedFlow = workflows.find((workflow) => workflow.id === selectedFlowId) ?? null;
  const selectedRun = runs.find((run) => run.id === selectedRunId) ?? null;
  const selectedChat = chats.find((chat) => chat.id === selectedChatId) ?? null;
  const workspaceRuns = selectedWorkspace
    ? runs.filter((run) => run.workspace_id === selectedWorkspace.id)
    : [];
  const unboundRuns = runs.filter((run) => !run.workspace_id);
  const flowLocked = selectedFlow
    ? runs.some((run) => run.workflow_id === selectedFlow.id && isActiveStatus(run.status))
    : false;
  const flowPreviousRuns =
    selectedFlow && selectedWorkspace
      ? runs.filter(
          (run) =>
            run.workflow_id === selectedFlow.id &&
            run.workspace_id === selectedWorkspace.id &&
            run.conversation_count > 0,
        )
      : [];
  const workspaceConversations = selectedWorkspace
    ? conversations.filter((conversation) => conversation.workspace_id === selectedWorkspace.id)
    : [];
  const workspaceChats = selectedWorkspace
    ? chats.filter((chat) => chat.workspace_id === selectedWorkspace.id)
    : [];

  async function createFlow() {
    try {
      const flow = await workflowsApi.create({
        name: '未命名流程',
        description: '',
        nodes: [newAgentNode(0)],
        edges: [],
      });
      setWorkflows((current) => [flow, ...current]);
      setSelectedFlowId(flow.id);
      setSelectedRunId(null);
      setSelectedChatId(null);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function selectWorkspace(workspace: WorkspaceRecord) {
    setSelectedWorkspaceId(workspace.id);
    setSelectedFlowId(null);
    setSelectedRunId(null);
    setSelectedChatId(null);
    setRunOnOpen(false);
  }

  function selectFlow(workflowId: string, runNow = false) {
    setSelectedFlowId(workflowId);
    setSelectedRunId(null);
    setSelectedChatId(null);
    setRunOnOpen(runNow);
  }

  function selectRun(run: RunSummary) {
    if (run.workspace_id) setSelectedWorkspaceId(run.workspace_id);
    setSelectedRunId(run.id);
    setSelectedFlowId(null);
    setSelectedChatId(null);
    setRunOnOpen(false);
  }

  function selectChat(chat: ChatThread) {
    setSelectedWorkspaceId(chat.workspace_id);
    setSelectedChatId(chat.id);
    setSelectedFlowId(null);
    setSelectedRunId(null);
    setRunOnOpen(false);
  }

  function runStarted(run: Run) {
    setRuns((current) => [
      {
        id: run.id,
        workflow_id: run.workflow_id,
        workspace_id: run.workspace_id,
        title: run.title,
        status: run.status,
        conversation_count: 0,
        created_at: run.created_at ?? new Date().toISOString(),
        finished_at: run.finished_at ?? null,
      },
      ...current.filter((item) => item.id !== run.id),
    ]);
    if (run.workspace_id) setSelectedWorkspaceId(run.workspace_id);
    setSelectedRunId(run.id);
    setSelectedFlowId(null);
    setSelectedChatId(null);
    setRunOnOpen(false);
  }

  function workspaceSaved(saved: WorkspaceRecord) {
    setWorkspaces((current) => {
      if (current.some((workspace) => workspace.id === saved.id)) {
        return current.map((workspace) => (workspace.id === saved.id ? saved : workspace));
      }
      const next = [...current];
      const defaultIndex = next.findIndex((workspace) => workspace.kind === 'scratch');
      next.splice(defaultIndex >= 0 ? defaultIndex + 1 : 0, 0, saved);
      return next;
    });
    setSelectedWorkspaceId(saved.id);
    setSelectedFlowId(null);
    setSelectedRunId(null);
    setSelectedChatId(null);
    setWorkspaceDialog(null);
  }

  async function deleteWorkspace(workspace: WorkspaceRecord) {
    if (!window.confirm(`删除工作区“${workspace.name}”？本地项目目录不会被删除。`)) return;
    try {
      await workspacesApi.remove(workspace.id);
      setWorkspaces((current) => current.filter((item) => item.id !== workspace.id));
      if (selectedWorkspaceId === workspace.id) {
        setSelectedWorkspaceId(null);
        setSelectedFlowId(null);
        setSelectedRunId(null);
        setSelectedChatId(null);
      }
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  return (
    <div className="workspace-shell">
      <aside className="workspace-sidebar">
        <div className="workspace-brand">
          <div className="brand-mark">
            <Sparkles size={18} />
          </div>
          <div>
            <strong>AsomForge</strong>
            <small>Agent 工作空间</small>
          </div>
        </div>
        <button className="new-flow-button" onClick={() => void createFlow()}>
          <Plus size={18} />
          新建流程模板
        </button>
        <div className="sidebar-section-label">
          <FolderTree size={14} /> 项目工作区
          <button
            type="button"
            className="sidebar-add-button"
            aria-label="新建工作区"
            title="新建工作区"
            onClick={() => setWorkspaceDialog({ mode: 'create' })}
          >
            <Plus size={14} />
          </button>
        </div>
        <nav className="flow-nav" aria-label="项目工作区列表">
          {workspaces.map((workspace) => {
            const workspaceRunCount = runs.filter(
              (run) => run.workspace_id === workspace.id,
            ).length;
            const isActive =
              workspace.id === selectedWorkspaceId &&
              !selectedFlowId &&
              !selectedRunId &&
              !selectedChatId;
            const recentRuns =
              workspace.id === selectedWorkspaceId
                ? runs.filter((run) => run.workspace_id === workspace.id).slice(0, 5)
                : [];
            return (
              <div className="flow-nav-group" key={workspace.id}>
                <button
                  className={`flow-nav-item workspace-nav-item ${isActive ? 'active' : ''}`}
                  onClick={() => selectWorkspace(workspace)}
                >
                  <FolderOpen size={15} />
                  <span>{workspace.name}</span>
                  <small>{workspaceRunCount}</small>
                </button>
                {!!recentRuns.length && (
                  <div className="run-nav">
                    {recentRuns.map((run) => (
                      <button
                        key={run.id}
                        className={`run-nav-item ${selectedRunId === run.id ? 'active' : ''}`}
                        onClick={() => selectRun(run)}
                      >
                        <i className={`run-dot ${run.status}`} />
                        <span>{run.title}</span>
                        <small>{statusLabel(run.status)}</small>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          {!!unboundRuns.length && (
            <div className="flow-nav-group">
              <div className="sidebar-group-label">历史运行</div>
              <div className="run-nav">
                {unboundRuns.slice(0, 5).map((run) => (
                  <button
                    key={run.id}
                    className={`run-nav-item ${selectedRunId === run.id ? 'active' : ''}`}
                    onClick={() => selectRun(run)}
                  >
                    <i className={`run-dot ${run.status}`} />
                    <span>{run.title}</span>
                    <small>{statusLabel(run.status)}</small>
                  </button>
                ))}
              </div>
            </div>
          )}
          {!loading && !workspaces.length && <p className="sidebar-empty">还没有工作区。</p>}
        </nav>
        <div className="sidebar-section-label template-label">
          <WorkflowIcon size={14} /> 流程模板
        </div>
        <nav className="flow-nav template-nav" aria-label="流程模板列表">
          {workflows.map((flow) => (
            <button
              key={flow.id}
              className={`flow-nav-item ${selectedFlowId === flow.id ? 'active' : ''}`}
              onClick={() => selectFlow(flow.id)}
            >
              <WorkflowIcon size={15} />
              <span>{flow.name}</span>
              <small>{flow.nodes.length}</small>
            </button>
          ))}
          {!loading && !workflows.length && <p className="sidebar-empty">还没有流程模板。</p>}
        </nav>
        <div className="workspace-sidebar-bottom">
          <button
            className="sidebar-link"
            onClick={() => {
              setInboxOpen(true);
              void load();
            }}
          >
            <InboxIcon size={15} />
            收件箱
            <small>{inbox.length}</small>
          </button>
          <button className="sidebar-link" onClick={() => setAgentsOpen(true)}>
            <Bot size={15} />
            Agent 配置
            <small>{agents.length}</small>
          </button>
          <button className="sidebar-link" onClick={onOpenConfiguration}>
            <SlidersHorizontal size={15} />
            配置中心
          </button>
          <ThemeToggle />
        </div>
      </aside>
      <main className="workspace-content">
        {error && (
          <div className="flow-banner error workspace-error" role="alert">
            {error}
          </div>
        )}
        {selectedRun ? (
          <RunCanvas
            key={selectedRun.id}
            runId={selectedRun.id}
            onBack={() => setSelectedRunId(null)}
            onChanged={load}
            onEditFlow={(workflowId) => selectFlow(workflowId)}
          />
        ) : selectedFlow ? (
          <FlowPage
            key={`${selectedFlow.id}-${selectedWorkspaceId ?? 'default'}`}
            workflow={selectedFlow}
            workspace={selectedWorkspace}
            agents={agents}
            previousRuns={flowPreviousRuns}
            autoRunOpen={runOnOpen}
            locked={flowLocked}
            onBack={() => {
              setSelectedFlowId(null);
              setRunOnOpen(false);
            }}
            onSaved={(saved) =>
              setWorkflows((current) =>
                current.map((item) => (item.id === saved.id ? saved : item)),
              )
            }
            onRunStarted={runStarted}
            onDeleted={() => {
              setWorkflows((current) => current.filter((item) => item.id !== selectedFlow.id));
              setRuns((current) => current.filter((run) => run.workflow_id !== selectedFlow.id));
              setSelectedFlowId(null);
            }}
          />
        ) : selectedChat ? (
          <ChatPage
            key={selectedChat.id}
            conversation={selectedChat}
            workspaceName={
              workspaces.find((workspace) => workspace.id === selectedChat.workspace_id)?.name
            }
            onBack={() => {
              setSelectedChatId(null);
              void load();
            }}
            onDeleted={() => {
              setChats((current) => current.filter((chat) => chat.id !== selectedChat.id));
              setSelectedChatId(null);
            }}
          />
        ) : selectedWorkspace ? (
          <ProjectHome
            workspace={selectedWorkspace}
            workflows={workflows}
            runs={workspaceRuns}
            conversations={workspaceConversations}
            chats={workspaceChats}
            loading={loading}
            onOpenRun={(runId) => {
              const run = runs.find((item) => item.id === runId);
              if (run) selectRun(run);
            }}
            onOpenConversation={(conversation) => {
              const run = runs.find((item) => item.id === conversation.last_run_id);
              if (run) selectRun(run);
            }}
            onOpenChat={selectChat}
            onNewChat={() => setNewChatOpen(true)}
            onOpenFlow={(workflowId, runNow) => selectFlow(workflowId, runNow)}
            onCreateFlow={() => void createFlow()}
            onOpenTriggers={() => setTriggersOpen(true)}
            onEditWorkspace={() =>
              setWorkspaceDialog({ mode: 'edit', workspace: selectedWorkspace })
            }
            onDeleteWorkspace={() => void deleteWorkspace(selectedWorkspace)}
          />
        ) : (
          <section className="workspace-empty">
            <div className="empty-orb">
              <WorkflowIcon size={30} />
            </div>
            <p className="eyebrow">项目工作区</p>
            <h1>为 Agent 准备一个本地项目</h1>
            <p>
              工作区指向本机目录，流程模板是全局可复用的链路。选择工作区后运行模板，
              每个节点都会留下对话、状态和正式产物。
            </p>
            <button
              className="primary large-button"
              onClick={() => setWorkspaceDialog({ mode: 'create' })}
            >
              <Plus size={18} />
              新建工作区
            </button>
            {loading && <span className="muted">正在读取工作区…</span>}
          </section>
        )}
      </main>
      {workspaceDialog && (
        <WorkspaceDialog
          workspace={workspaceDialog.mode === 'edit' ? workspaceDialog.workspace : null}
          onSaved={workspaceSaved}
          onClose={() => setWorkspaceDialog(null)}
        />
      )}
      {agentsOpen && (
        <AgentProfilesDialog
          profiles={agents}
          onChanged={setAgents}
          onClose={() => setAgentsOpen(false)}
        />
      )}
      {triggersOpen && selectedWorkspace && (
        <TriggersDialog
          workspace={selectedWorkspace}
          workflows={workflows}
          onClose={() => setTriggersOpen(false)}
        />
      )}
      {newChatOpen && selectedWorkspace && (
        <NewChatDialog
          agents={agents}
          workspaceId={selectedWorkspace.id}
          onCreated={(chat) => {
            setChats((current) => [chat, ...current]);
            setNewChatOpen(false);
            selectChat(chat);
          }}
          onClose={() => setNewChatOpen(false)}
        />
      )}
      {inboxOpen && (
        <InboxDialog
          items={inbox}
          loading={loading}
          onRefresh={() => load()}
          onOpenRun={(runId) => {
            const item = inbox.find((entry) => entry.run_id === runId);
            if (item?.workspace_id) setSelectedWorkspaceId(item.workspace_id);
            setSelectedFlowId(null);
            setSelectedRunId(runId);
            setInboxOpen(false);
          }}
          onClose={() => setInboxOpen(false)}
        />
      )}
    </div>
  );
}
