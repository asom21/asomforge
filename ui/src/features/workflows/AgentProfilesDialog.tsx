// 管理可复用的 Agent 配置列表，并打开配置编辑弹窗。
import { useEffect, useState } from 'react';
import { Bot, Pencil, Plus, Trash2, X } from 'lucide-react';
import { agentsApi, type AgentProfile } from '../../api/agents';
import { api, errorMessage, type Resource } from '../../api/client';
import { platformsApi, type PlatformSettings } from '../../api/platforms';
import { Modal } from '../../components/Modal';
import { platformNames } from '../configuration/catalog';
import { AgentProfileEditor } from './AgentProfileEditor';

export function AgentProfilesDialog({
  profiles,
  onChanged,
  onClose,
}: {
  profiles: AgentProfile[];
  onChanged: (profiles: AgentProfile[]) => void;
  onClose: () => void;
}) {
  const [skills, setSkills] = useState<Resource[]>([]);
  const [prompts, setPrompts] = useState<Resource[]>([]);
  const [platforms, setPlatforms] = useState<PlatformSettings[]>([]);
  const [editing, setEditing] = useState<AgentProfile | 'new' | null>(null);
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api.list('skills', controller.signal),
      api.list('prompts', controller.signal),
      platformsApi.list(),
    ])
      .then(([nextSkills, nextPrompts, catalog]) => {
        if (controller.signal.aborted) return;
        setSkills(nextSkills.filter((item) => item.enabled));
        setPrompts(nextPrompts.filter((item) => item.enabled));
        setPlatforms(catalog.platforms);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      });
    return () => controller.abort();
  }, []);

  async function refresh() {
    try {
      onChanged(await agentsApi.list());
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function remove(profile: AgentProfile) {
    if (!window.confirm(`删除 Agent 配置“${profile.name}”？被组织或对话引用时不能删除。`)) return;
    setDeleting(profile.id);
    try {
      await agentsApi.remove(profile.id);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setDeleting(null);
    }
  }

  async function saved() {
    setEditing(null);
    await refresh();
  }

  return (
    <>
      <Modal onClose={onClose} label="Agent 配置" className="workspace-dialog agent-manager-dialog">
        <header className="dialog-header">
          <div>
            <p className="muted">全局配置 / 可复用角色</p>
            <h2>Agent 配置</h2>
          </div>
          <div className="dialog-head-actions">
            <button type="button" className="primary" onClick={() => setEditing('new')}>
              <Plus size={15} />
              新建 Agent
            </button>
            <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
              <X size={19} />
            </button>
          </div>
        </header>
        <div className="dialog-body agent-manager-body">
          <p className="agent-manager-hint">
            节点可以引用这里的 Agent 配置；角色定义只维护一份，平台、模型、Prompt、Skill
            和权限会随配置复用。
          </p>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
          <div className="agent-profile-list">
            {profiles.map((profile) => (
              <article key={profile.id} className="agent-profile-row">
                <div className="agent-profile-icon">
                  <Bot size={18} />
                </div>
                <div className="agent-profile-main">
                  <strong>{profile.name}</strong>
                  <small>{profile.description || '未填写说明'}</small>
                </div>
                <div className="agent-profile-meta">
                  <span>{platformNames[profile.platform]}</span>
                  <span>{profile.model || '平台默认模型'}</span>
                  <span>{profile.skill_ids?.length ?? 0} 个 Skill</span>
                </div>
                <div className="agent-profile-actions">
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={`编辑 ${profile.name}`}
                    title="编辑"
                    onClick={() => setEditing(profile)}
                  >
                    <Pencil size={15} />
                  </button>
                  <button
                    type="button"
                    className="icon-button danger-icon"
                    aria-label={`删除 ${profile.name}`}
                    title="删除"
                    disabled={deleting === profile.id}
                    onClick={() => void remove(profile)}
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </article>
            ))}
            {!profiles.length && (
              <div className="panel-empty">
                <p>还没有 Agent 配置。</p>
                <small>创建后，流程节点可以直接引用同一份角色定义。</small>
              </div>
            )}
          </div>
        </div>
        <footer className="dialog-footer">
          <span className="muted">被组织模板或对话引用的 Agent 配置不能删除</span>
          <div>
            <button type="button" onClick={onClose}>
              关闭
            </button>
          </div>
        </footer>
      </Modal>
      {editing && (
        <AgentProfileEditor
          profile={editing === 'new' ? undefined : editing}
          skills={skills}
          prompts={prompts}
          platforms={platforms}
          onSaved={() => void saved()}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}
