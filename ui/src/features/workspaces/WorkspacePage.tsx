// 组织工作区侧栏、组织实例页面、运行画布和独立对话之间的切换。
import { useCallback, useEffect, useState } from 'react';
import { FolderOpen, Plus } from 'lucide-react';
import { agentsApi, type AgentProfile } from '../../api/agents';
import { chatsApi, type Conversation as ChatThread } from '../../api/chats';
import { errorMessage } from '../../api/client';
import { instancesApi, type OrganizationInstance } from '../../api/instances';
import { organizationsApi, type Organization } from '../../api/organizations';
import { runsApi, type RunSummary } from '../../api/runs';
import { workspacesApi, type Workspace } from '../../api/workspaces';
import { ChatPage } from '../workflows/ChatPage';
import { NewChatDialog } from '../workflows/NewChatDialog';
import { WorkspaceDialog } from '../workflows/WorkspaceDialog';
import { RunCanvas } from '../runs/RunCanvas';
import { isActiveStatus, statusLabel } from '../runs/status';
import { InstallInstanceDialog } from './InstallInstanceDialog';
import { InstancePage } from './InstancePage';
import { WorkspaceHome } from './WorkspaceHome';

function initialParam(key: string): string | null {
  return new URLSearchParams(window.location.search).get(key);
}

export function WorkspacePage() {
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [instances, setInstances] = useState<OrganizationInstance[]>([]);
  const [agents, setAgents] = useState<AgentProfile[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [chats, setChats] = useState<ChatThread[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState<string | null>(() =>
    initialParam('workspace'),
  );
  const [selectedInstanceId, setSelectedInstanceId] = useState<string | null>(() =>
    initialParam('instance'),
  );
  const [selectedRunId, setSelectedRunId] = useState<string | null>(() => initialParam('run'));
  const [selectedChatId, setSelectedChatId] = useState<string | null>(() => initialParam('chat'));
  const [workspaceDialog, setWorkspaceDialog] = useState<
    { mode: 'create' } | { mode: 'edit'; workspace: Workspace } | null
  >(null);
  const [installOpen, setInstallOpen] = useState(false);
  const [newChatOpen, setNewChatOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [nextWorkspaces, nextOrganizations, nextInstances, nextAgents, nextRuns, nextChats] =
        await Promise.all([
          workspacesApi.list(signal),
          organizationsApi.list(signal),
          instancesApi.list(undefined, signal),
          agentsApi.list(signal),
          runsApi.list({}, signal),
          chatsApi.list(undefined, signal),
        ]);
      setWorkspaces(nextWorkspaces);
      setOrganizations(nextOrganizations);
      setInstances(nextInstances);
      setAgents(nextAgents);
      setRuns(nextRuns);
      setChats(nextChats);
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
      if (selectedInstanceId) {
        const instance = instances.find((item) => item.id === selectedInstanceId);
        if (instance) return instance.workspace_id;
      }
      return workspaces.find((workspace) => workspace.kind === 'scratch')?.id ?? workspaces[0].id;
    });
  }, [workspaces, instances, selectedInstanceId]);

  useEffect(() => {
    const url = new URL(window.location.href);
    const pairs: [string, string | null][] = [
      ['workspace', selectedWorkspaceId],
      ['instance', selectedInstanceId],
      ['run', selectedRunId],
      ['chat', selectedChatId],
    ];
    for (const [key, value] of pairs) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    window.history.replaceState(null, '', url);
  }, [selectedWorkspaceId, selectedInstanceId, selectedRunId, selectedChatId]);

  const selectedWorkspace =
    workspaces.find((workspace) => workspace.id === selectedWorkspaceId) ?? null;
  const selectedInstance = instances.find((instance) => instance.id === selectedInstanceId) ?? null;
  const selectedChat = chats.find((chat) => chat.id === selectedChatId) ?? null;
  const workspaceInstances = selectedWorkspace
    ? instances.filter((instance) => instance.workspace_id === selectedWorkspace.id)
    : [];
  const workspaceRuns = selectedWorkspace
    ? runs.filter((run) => run.workspace_id === selectedWorkspace.id)
    : [];
  const workspaceChats = selectedWorkspace
    ? chats.filter((chat) => chat.workspace_id === selectedWorkspace.id)
    : [];

  function selectWorkspaceNext(workspace: Workspace) {
    setSelectedWorkspaceId(workspace.id);
    setSelectedInstanceId(null);
    setSelectedRunId(null);
    setSelectedChatId(null);
  }

  function workspaceSaved(saved: Workspace) {
    setWorkspaces((current) => {
      if (current.some((workspace) => workspace.id === saved.id)) {
        return current.map((workspace) => (workspace.id === saved.id ? saved : workspace));
      }
      const next = [...current];
      const defaultIndex = next.findIndex((workspace) => workspace.kind === 'scratch');
      next.splice(defaultIndex >= 0 ? defaultIndex + 1 : 0, 0, saved);
      return next;
    });
    selectWorkspaceNext(saved);
    setWorkspaceDialog(null);
  }

  async function deleteWorkspace(workspace: Workspace) {
    if (!window.confirm(`删除工作区“${workspace.name}”？本地项目目录不会被删除。`)) return;
    try {
      await workspacesApi.remove(workspace.id);
      setWorkspaces((current) => current.filter((item) => item.id !== workspace.id));
      if (selectedWorkspaceId === workspace.id) selectWorkspaceNext(workspaces[0]);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function openRun(runId: string, fallback?: { instanceId: string; workspaceId: string }) {
    const found = runs.find((item) => item.id === runId);
    const instanceId = found?.instance_id ?? fallback?.instanceId ?? null;
    const workspaceId = found?.workspace_id ?? fallback?.workspaceId ?? selectedWorkspaceId;
    if (workspaceId) setSelectedWorkspaceId(workspaceId);
    if (instanceId) setSelectedInstanceId(instanceId);
    setSelectedRunId(runId);
    setSelectedChatId(null);
  }

  function selectChat(chat: ChatThread) {
    setSelectedWorkspaceId(chat.workspace_id);
    setSelectedChatId(chat.id);
    setSelectedInstanceId(null);
    setSelectedRunId(null);
  }

  return (
    <div className="workspace-shell">
      <aside className="workspace-sidebar">
        <div className="sidebar-section-label">
          <FolderOpen size={14} /> 工作区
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
        <nav className="flow-nav" aria-label="工作区列表">
          {workspaces.map((workspace) => {
            const count =
              instances.filter((item) => item.workspace_id === workspace.id).length +
              runs.filter((run) => run.workspace_id === workspace.id).length;
            const active =
              workspace.id === selectedWorkspaceId &&
              !selectedInstanceId &&
              !selectedRunId &&
              !selectedChatId;
            return (
              <div className="flow-nav-group" key={workspace.id}>
                <button
                  type="button"
                  className={`flow-nav-item workspace-nav-item ${active ? 'active' : ''}`}
                  onClick={() => selectWorkspaceNext(workspace)}
                >
                  <FolderOpen size={15} />
                  <span>{workspace.name}</span>
                  <small>{count}</small>
                </button>
                {workspace.id === selectedWorkspaceId && (
                  <div className="run-nav">
                    {instances
                      .filter((item) => item.workspace_id === workspace.id)
                      .map((instance) => {
                        const busy = runs.some(
                          (run) => run.instance_id === instance.id && isActiveStatus(run.status),
                        );
                        return (
                          <button
                            key={instance.id}
                            type="button"
                            className={`run-nav-item ${selectedInstanceId === instance.id && !selectedRunId ? 'active' : ''}`}
                            onClick={() => {
                              setSelectedInstanceId(instance.id);
                              setSelectedRunId(null);
                              setSelectedChatId(null);
                            }}
                          >
                            <i className={`run-dot ${busy ? 'running' : 'succeeded'}`} />
                            <span>{instance.name}</span>
                            <small>{busy ? '执行中' : '空闲'}</small>
                          </button>
                        );
                      })}
                    {chats
                      .filter((chat) => chat.workspace_id === workspace.id)
                      .map((chat) => (
                        <button
                          key={chat.id}
                          type="button"
                          className={`run-nav-item ${selectedChatId === chat.id ? 'active' : ''}`}
                          onClick={() => selectChat(chat)}
                        >
                          <i className="run-dot chat" />
                          <span>{chat.title}</span>
                          <small>{statusLabel(chat.status || 'chat')}</small>
                        </button>
                      ))}
                  </div>
                )}
              </div>
            );
          })}
          {!loading && !workspaces.length && <p className="sidebar-empty">还没有工作区。</p>}
        </nav>
      </aside>
      <div className="workspace-content">
        {error && (
          <div className="flow-banner error workspace-error" role="alert">
            {error}
          </div>
        )}
        {selectedRunId ? (
          <RunCanvas
            key={selectedRunId}
            runId={selectedRunId}
            onBack={() => {
              setSelectedRunId(null);
              void load();
            }}
            onChanged={load}
            onOpenInstance={() => {
              const run = runs.find((item) => item.id === selectedRunId);
              if (run) {
                setSelectedWorkspaceId(run.workspace_id);
                setSelectedInstanceId(run.instance_id);
              }
              setSelectedRunId(null);
            }}
          />
        ) : selectedInstance ? (
          <InstancePage
            key={selectedInstance.id}
            instance={selectedInstance}
            organization={
              organizations.find(
                (item) =>
                  item.id === selectedInstance.organization_id &&
                  item.revision === selectedInstance.organization_revision,
              ) ??
              organizations.find((item) => item.id === selectedInstance.organization_id) ??
              null
            }
            agents={agents}
            onBack={() => setSelectedInstanceId(null)}
            onOpenRun={(runId) => openRun(runId)}
            onStarted={(summary) => {
              setRuns((current) => [summary, ...current.filter((item) => item.id !== summary.id)]);
              setSelectedRunId(summary.id);
            }}
            onUpdated={(saved) => {
              setInstances((current) =>
                current.map((item) => (item.id === saved.id ? saved : item)),
              );
              void load();
            }}
            onDeleted={() => {
              setInstances((current) => current.filter((item) => item.id !== selectedInstance.id));
              setSelectedInstanceId(null);
              void load();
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
          <WorkspaceHome
            workspace={selectedWorkspace}
            instances={workspaceInstances}
            organizations={organizations}
            runs={workspaceRuns}
            chats={workspaceChats}
            loading={loading}
            onOpenInstance={(instance) => {
              setSelectedInstanceId(instance.id);
              setSelectedRunId(null);
              setSelectedChatId(null);
            }}
            onInstall={() => setInstallOpen(true)}
            onOpenRun={(run) =>
              openRun(run.id, { instanceId: run.instance_id, workspaceId: run.workspace_id })
            }
            onOpenChat={selectChat}
            onNewChat={() => setNewChatOpen(true)}
            onEditWorkspace={() =>
              setWorkspaceDialog({ mode: 'edit', workspace: selectedWorkspace })
            }
            onDeleteWorkspace={() => void deleteWorkspace(selectedWorkspace)}
          />
        ) : (
          <section className="workspace-empty">
            <p className="eyebrow">工作区</p>
            <h1>登记一个本地项目</h1>
            <p>工作区用于安装 Agent 组织实例或发起不归属 Run 的独立对话。</p>
            <button
              className="primary large-button"
              onClick={() => setWorkspaceDialog({ mode: 'create' })}
            >
              <Plus size={18} />
              新建工作区
            </button>
          </section>
        )}
      </div>
      {workspaceDialog && (
        <WorkspaceDialog
          workspace={workspaceDialog.mode === 'edit' ? workspaceDialog.workspace : null}
          onSaved={workspaceSaved}
          onClose={() => setWorkspaceDialog(null)}
        />
      )}
      {installOpen && selectedWorkspace && (
        <InstallInstanceDialog
          workspace={selectedWorkspace}
          organizations={organizations}
          onCreated={(instance) => {
            setInstances((current) => [instance, ...current]);
            setInstallOpen(false);
            setSelectedInstanceId(instance.id);
            setSelectedRunId(null);
            setSelectedChatId(null);
          }}
          onClose={() => setInstallOpen(false)}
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
    </div>
  );
}
