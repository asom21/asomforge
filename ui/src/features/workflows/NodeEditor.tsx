// 在弹窗中编辑节点名称、Agent 配置引用和本节点的完成策略。
import { useEffect, useState, type FormEvent } from 'react';
import { Bot, Check, Trash2, X } from 'lucide-react';
import type { AgentProfile } from '../../api/agents';
import type { Resource } from '../../api/client';
import type { PlatformSettings } from '../../api/platforms';
import type { AgentNode } from '../../api/workflows';
import { Modal } from '../../components/Modal';
import { platformNames } from '../configuration/catalog';

export function NodeEditor({
  node,
  agents,
  skills,
  prompts,
  platforms,
  onApply,
  onClose,
  onDelete,
}: {
  node: AgentNode;
  agents: AgentProfile[];
  skills: Resource[];
  prompts: Resource[];
  platforms: PlatformSettings[];
  onApply: (node: AgentNode) => void;
  onClose: () => void;
  onDelete: () => void;
}) {
  const [draft, setDraft] = useState(node);

  useEffect(() => {
    setDraft(node);
  }, [node]);

  const update = (patch: Partial<AgentNode>) => setDraft({ ...draft, ...patch });
  const profile = agents.find((item) => item.id === draft.profile_id);
  const models = platforms.find((item) => item.platform === draft.platform)?.models ?? [];
  const listId = `node-models-${draft.id}`;
  const toggleSkill = (id: string) => {
    const current = draft.skill_ids ?? [];
    update({
      skill_ids: current.includes(id) ? current.filter((value) => value !== id) : [...current, id],
    });
  };

  function selectProfile(profileId: string) {
    if (profileId) {
      update({ profile_id: profileId });
      return;
    }
    const current = agents.find((item) => item.id === draft.profile_id);
    update({
      profile_id: '',
      platform: current?.platform ?? draft.platform,
      prompt: current?.prompt ?? draft.prompt,
      model: current?.model ?? draft.model,
      skill_ids: current?.skill_ids ?? draft.skill_ids,
      permission_mode: current?.permission_mode ?? draft.permission_mode,
      allow_questions: current?.allow_questions ?? draft.allow_questions,
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onApply(draft);
  }

  return (
    <Modal onClose={onClose} label="编辑 Agent 节点" className="workspace-dialog node-dialog">
      <form onSubmit={submit}>
        <header className="dialog-header">
          <div>
            <p className="muted">Agent 节点 / {profile ? profile.name : '本地配置'}</p>
            <h2>{draft.name || '未命名节点'}</h2>
          </div>
          <div className="dialog-head-actions">
            <button
              type="button"
              className="icon-button danger-icon"
              aria-label="删除节点"
              title="删除节点"
              onClick={onDelete}
            >
              <Trash2 size={17} />
            </button>
            <button type="button" className="icon-button" aria-label="取消" onClick={onClose}>
              <X size={19} />
            </button>
          </div>
        </header>
        <div className="dialog-body">
          <div className="dialog-columns">
            <label className="wf-field">
              <span>节点名称</span>
              <input
                value={draft.name}
                maxLength={120}
                onChange={(event) => update({ name: event.target.value })}
              />
            </label>
            <label className="wf-field">
              <span>Agent 配置</span>
              <select
                value={draft.profile_id ?? ''}
                onChange={(event) => selectProfile(event.target.value)}
              >
                <option value="">自定义（在本节点填写）</option>
                {agents.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
              <small>引用后由配置提供平台、模型、Prompt、Skill 和权限。</small>
            </label>
          </div>
          {profile ? (
            <section className="agent-reference" aria-label="引用的 Agent 配置">
              <div className="agent-reference-heading">
                <span className="agent-profile-icon">
                  <Bot size={17} />
                </span>
                <div>
                  <strong>{profile.name}</strong>
                  <small>{profile.description || '未填写说明'}</small>
                </div>
              </div>
              <div className="agent-reference-meta">
                <span>{platformNames[profile.platform]}</span>
                <span>{profile.model || '平台默认模型'}</span>
                <span>{profile.permission_mode === 'full_auto' ? '全自动' : '逐次确认'}</span>
                <span>{profile.skill_ids?.length ?? 0} 个 Skill</span>
                <span>{profile.allow_questions ? '允许提问' : '禁止提问'}</span>
              </div>
              <pre className="agent-reference-prompt">{profile.prompt}</pre>
            </section>
          ) : (
            <>
              <div className="dialog-columns">
                <label className="wf-field">
                  <span>运行平台</span>
                  <select
                    value={draft.platform}
                    onChange={(event) =>
                      update({ platform: event.target.value as AgentNode['platform'] })
                    }
                  >
                    {platforms.map((item) => (
                      <option key={item.platform} value={item.platform}>
                        {platformNames[item.platform]}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="wf-field">
                  <span>模型</span>
                  <input
                    value={draft.model ?? ''}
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
              </div>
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
                  rows={10}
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
            </>
          )}
          <label className="wf-toggle-row">
            <span>
              <strong>完成后需要确认</strong>
              <small>开启后节点结束会停在“待确认”，通过后才进入下一节点</small>
            </span>
            <input
              type="checkbox"
              checked={draft.completion_mode === 'confirm'}
              onChange={(event) =>
                update({ completion_mode: event.target.checked ? 'confirm' : 'auto' })
              }
            />
          </label>
        </div>
        <footer className="dialog-footer">
          <span className="muted">
            {agents.length
              ? '修改先应用到画布，保存流程后才持久化'
              : '还没有 Agent 配置，可在侧栏“Agent 配置”中创建'}
          </span>
          <div>
            <button type="button" onClick={onClose}>
              取消
            </button>
            <button type="submit" className="primary">
              <Check size={16} />
              应用修改
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
