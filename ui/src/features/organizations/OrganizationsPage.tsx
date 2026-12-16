// 展示全局 Agent 组织模板列表并进入画布编辑器。
import { useCallback, useEffect, useState } from 'react';
import { ArrowRight, Bot, Plus, Users, Workflow as WorkflowIcon } from 'lucide-react';
import { agentsApi, type AgentProfile } from '../../api/agents';
import { errorMessage } from '../../api/client';
import { organizationsApi, type Organization } from '../../api/organizations';
import { AgentAvatar, agentSeed } from '../../components/AgentAvatar';
import { AgentProfilesDialog } from '../workflows/AgentProfilesDialog';
import { newAgentNode } from '../workflows/model';
import { OrganizationEditor } from './OrganizationEditor';

export function OrganizationsPage() {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [agents, setAgents] = useState<AgentProfile[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(() =>
    new URLSearchParams(window.location.search).get('org'),
  );
  const [agentsOpen, setAgentsOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [nextOrganizations, nextAgents] = await Promise.all([
        organizationsApi.list(signal),
        agentsApi.list(signal),
      ]);
      setOrganizations(nextOrganizations);
      setAgents(nextAgents);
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

  function select(organizationId: string | null) {
    setSelectedId(organizationId);
    const url = new URL(window.location.href);
    if (organizationId) url.searchParams.set('org', organizationId);
    else url.searchParams.delete('org');
    window.history.replaceState(null, '', url);
  }

  async function create() {
    try {
      const organization = await organizationsApi.create({
        name: '未命名组织',
        description: '',
        nodes: [newAgentNode(0)],
        edges: [],
      });
      setOrganizations((current) => [organization, ...current]);
      select(organization.id);
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  const selected = organizations.find((item) => item.id === selectedId) ?? null;
  if (selected) {
    return (
      <OrganizationEditor
        key={selected.id}
        organization={selected}
        agents={agents}
        onBack={() => select(null)}
        onSaved={(saved) =>
          setOrganizations((current) =>
            current.map((item) => (item.id === saved.id ? saved : item)),
          )
        }
        onDeleted={() => {
          setOrganizations((current) => current.filter((item) => item.id !== selected.id));
          select(null);
        }}
      />
    );
  }

  return (
    <div className="page-frame">
      <header className="page-header">
        <div>
          <p className="eyebrow">Agent 组织</p>
          <h1>组织模板</h1>
          <p className="page-subtitle">
            组织是全局可复用的成员与协作图模板。安装到工作区后形成独立实例，成员通过 handoff
            工具自行选择下游，允许成环。
          </p>
        </div>
        <div className="project-actions">
          <button type="button" onClick={() => setAgentsOpen(true)}>
            <Bot size={15} />
            Agent 配置
            <small>{agents.length}</small>
          </button>
          <button type="button" className="primary" onClick={() => void create()}>
            <Plus size={16} />
            新建组织
          </button>
        </div>
      </header>
      {error && (
        <div className="flow-banner error" role="alert">
          {error}
        </div>
      )}
      <div className="org-grid">
        {organizations.map((organization) => (
          <article key={organization.id} className="org-card">
            <div className="org-card-head">
              <span className="org-card-icon">
                <WorkflowIcon size={18} />
              </span>
              <div>
                <strong>{organization.name}</strong>
                <small>
                  r{organization.revision} · {organization.nodes.length} 个成员 ·{' '}
                  {organization.edges?.length ?? 0} 条协作线
                </small>
              </div>
            </div>
            <p>{organization.description || '还没有填写组织说明。'}</p>
            <div className="org-card-members">
              {organization.nodes.slice(0, 6).map((node) => (
                <span key={node.id} title={node.name}>
                  <AgentAvatar seed={agentSeed(node)} name={node.name} size={30} />
                </span>
              ))}
              {organization.nodes.length > 6 && <em>+{organization.nodes.length - 6}</em>}
            </div>
            <button type="button" onClick={() => select(organization.id)}>
              <Users size={14} />
              打开编辑器
              <ArrowRight size={14} />
            </button>
          </article>
        ))}
        {!organizations.length && !loading && (
          <div className="panel-empty org-empty">
            <p>还没有组织模板。</p>
            <small>创建成员和协作连线，再把组织安装到工作区中运行。</small>
          </div>
        )}
        {loading && !organizations.length && (
          <div className="panel-empty">
            <p>正在读取组织模板…</p>
          </div>
        )}
      </div>
      {agentsOpen && (
        <AgentProfilesDialog
          profiles={agents}
          onChanged={setAgents}
          onClose={() => setAgentsOpen(false)}
        />
      )}
    </div>
  );
}
