// 新建或编辑可被流程节点复用的 Agent 配置。
import { useState, type FormEvent } from 'react';
import { Check, X } from 'lucide-react';
import { agentsApi, type AgentProfile, type AgentProfileDraft } from '../../api/agents';
import { errorMessage, type Resource } from '../../api/client';
import type { PlatformSettings } from '../../api/platforms';
import { Modal } from '../../components/Modal';
import { platformNames } from '../configuration/catalog';

export function AgentProfileEditor({
  profile,
  skills,
  prompts,
  platforms,
  onSaved,
  onClose,
}: {
  profile?: AgentProfile;
  skills: Resource[];
  prompts: Resource[];
  platforms: PlatformSettings[];
  onSaved: (profile: AgentProfile) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<AgentProfileDraft>(() => ({
    name: profile?.name ?? '',
    description: profile?.description ?? '',
    platform: profile?.platform ?? 'codex',
    prompt: profile?.prompt ?? '',
    model: profile?.model ?? '',
    skill_ids: profile?.skill_ids ?? [],
    permission_mode: profile?.permission_mode ?? 'approval',
    allow_questions: profile?.allow_questions ?? true,
    revision: profile?.revision,
  }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const models = platforms.find((item) => item.platform === draft.platform)?.models ?? [];
  const listId = `agent-models-${profile?.id ?? 'new'}`;
  const update = (patch: Partial<AgentProfileDraft>) => setDraft({ ...draft, ...patch });
  const toggleSkill = (id: string) => {
    const current = draft.skill_ids ?? [];
    update({
      skill_ids: current.includes(id) ? current.filter((value) => value !== id) : [...current, id],
    });
  };

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft.name.trim() || !draft.prompt.trim()) return;
    setSaving(true);
    setError('');
    try {
      const payload = {
        ...draft,
        name: draft.name.trim(),
        prompt: draft.prompt,
        model: draft.model ?? '',
        revision: profile?.revision,
      };
      const saved = profile
        ? await agentsApi.update(profile.id, payload)
        : await agentsApi.create({ ...payload, revision: undefined });
      onSaved(saved);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      onClose={onClose}
      label={profile ? '编辑 Agent 配置' : '新建 Agent 配置'}
      className="workspace-dialog node-dialog"
    >
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">Agent 配置 / 全局复用</p>
            <h2>{profile ? '编辑 Agent' : '新建 Agent'}</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body">
          <div className="dialog-columns">
            <label className="wf-field">
              <span>名称</span>
              <input
                value={draft.name}
                maxLength={120}
                autoFocus
                onChange={(event) => update({ name: event.target.value })}
                placeholder="例如：需求分析 Agent"
              />
            </label>
            <label className="wf-field">
              <span>运行平台</span>
              <select
                value={draft.platform}
                onChange={(event) =>
                  update({ platform: event.target.value as AgentProfileDraft['platform'] })
                }
              >
                {platforms.map((item) => (
                  <option key={item.platform} value={item.platform}>
                    {platformNames[item.platform]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="wf-field">
            <span>说明</span>
            <input
              value={draft.description}
              onChange={(event) => update({ description: event.target.value })}
              placeholder="记录这个 Agent 的职责，方便在节点中选用"
            />
          </label>
          <div className="dialog-columns">
            <label className="wf-field">
              <span>模型</span>
              <input
                value={draft.model}
                list={listId}
                onChange={(event) => update({ model: event.target.value })}
                placeholder="留空使用平台默认模型"
                spellCheck={false}
              />
              <datalist id={listId}>
                {models.map((model) => (
                  <option key={model} value={model} />
                ))}
              </datalist>
            </label>
            <div className="wf-field">
              <span>权限模式</span>
              <div className="segmented" role="group" aria-label="权限模式">
                <button
                  type="button"
                  className={draft.permission_mode === 'approval' ? 'selected' : ''}
                  onClick={() => update({ permission_mode: 'approval' })}
                >
                  逐次确认
                </button>
                <button
                  type="button"
                  className={draft.permission_mode === 'full_auto' ? 'selected' : ''}
                  onClick={() => update({ permission_mode: 'full_auto' })}
                >
                  全自动
                </button>
              </div>
            </div>
          </div>
          <label className="wf-field">
            <span>从 Prompt 快速复制</span>
            <select
              value=""
              onChange={(event) => {
                const prompt = prompts.find((item) => item.id === event.target.value);
                if (prompt) update({ prompt: String(prompt.config.content ?? '') });
              }}
            >
              <option value="">选择一个 Prompt…</option>
              {prompts.map((prompt) => (
                <option key={prompt.id} value={prompt.id}>
                  {prompt.name}
                </option>
              ))}
            </select>
          </label>
          <label className="wf-field">
            <span>Agent Prompt</span>
            <textarea
              rows={8}
              value={draft.prompt}
              onChange={(event) => update({ prompt: event.target.value })}
              placeholder="描述这个 Agent 的角色、职责和输出要求"
            />
          </label>
          <label className="wf-toggle-row">
            <span>
              <strong>允许向用户提问</strong>
              <small>开启后 CLI 原生提问会暂停节点，等待界面回答</small>
            </span>
            <input
              type="checkbox"
              checked={draft.allow_questions}
              onChange={(event) => update({ allow_questions: event.target.checked })}
            />
          </label>
          <section className="picker-block">
            <div className="wf-section-label">
              <h3>Skill</h3>
              <span>{draft.skill_ids?.length ?? 0} 个</span>
            </div>
            {skills.length ? (
              <div className="picker-list">
                {skills.map((skill) => (
                  <label key={skill.id} className="picker-item">
                    <input
                      type="checkbox"
                      checked={(draft.skill_ids ?? []).includes(skill.id)}
                      onChange={() => toggleSkill(skill.id)}
                    />
                    <span>
                      <strong>{skill.name}</strong>
                      <small>{skill.description || '未填写说明'}</small>
                    </span>
                  </label>
                ))}
              </div>
            ) : (
              <p className="muted">还没有可用的 Skill。</p>
            )}
          </section>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">Agent 配置保存后可在多个节点中复用</span>
          <div>
            <button type="button" onClick={onClose} disabled={saving}>
              取消
            </button>
            <button
              type="submit"
              className="primary"
              disabled={saving || !draft.name.trim() || !draft.prompt.trim()}
            >
              <Check size={16} />
              {saving ? '保存中…' : '保存 Agent'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
