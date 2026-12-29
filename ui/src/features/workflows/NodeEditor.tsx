// 在弹窗中编辑组织成员节点：引用 Agent 配置或填写内联 Claude 配置。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, Trash2, X } from 'lucide-react';
import type { AgentProfile } from '../../api/agents';
import { ORGANIZATION_PLATFORM } from './model';
import type { Resource } from '../../api/client';
import type { PlatformSettings } from '../../api/platforms';
import type { AgentNode } from '../../api/organizations';
import { Modal } from '../../components/Modal';

export function NodeEditor({
  node,
  agents,
  skills,
  platforms,
  onApply,
  onClose,
  onDelete,
}: {
  node: AgentNode;
  agents: AgentProfile[];
  skills: Resource[];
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
  const claudeProfiles = agents.filter((item) => item.platform === ORGANIZATION_PLATFORM);
  const profile = agents.find((item) => item.id === draft.profile_id);
  const models = platforms.find((item) => item.platform === ORGANIZATION_PLATFORM)?.models ?? [];
  const listId = `node-models-${draft.id}`;
  const toggleSkill = (id: string) => {
    const current = draft.skill_ids ?? [];
    update({
      skill_ids: current.includes(id) ? current.filter((value) => value !== id) : [...current, id],
    });
  };

  function selectProfile(profileId: string) {
    if (profileId) {
      update({ profile_id: profileId, platform: ORGANIZATION_PLATFORM });
      return;
    }
    const current = agents.find((item) => item.id === draft.profile_id);
    update({
      profile_id: '',
      platform: ORGANIZATION_PLATFORM,
      prompt: current?.prompt ?? draft.prompt,
      model: current?.model ?? draft.model,
      skill_ids: current?.skill_ids ?? draft.skill_ids,
      permission_mode: current?.permission_mode ?? draft.permission_mode,
      allow_questions: current?.allow_questions ?? draft.allow_questions,
    });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onApply({ ...draft, platform: ORGANIZATION_PLATFORM, name: draft.name.trim() || '未命名节点' });
  }

  return (
    <Modal onClose={onClose} label="编辑组织成员" className="workspace-dialog node-dialog">
      <form onSubmit={submit}>
        <header className="dialog-header">
          <div>
            <p className="muted">组织成员 / {profile ? profile.name : '内联配置'}</p>
            <h2>{draft.name || '未命名成员'}</h2>
          </div>
          <div className="dialog-head-actions">
            <button
              type="button"
              className="icon-button danger-icon"
              aria-label="删除成员"
              title="删除成员"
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
              <span>成员名称</span>
              <input
                value={draft.name}
                maxLength={120}
                autoFocus
                onChange={(event) => update({ name: event.target.value })}
              />
            </label>
            <label className="wf-field">
              <span>Agent 配置</span>
              <select
                value={draft.profile_id ?? ''}
                onChange={(event) => selectProfile(event.target.value)}
              >
                <option value="">内联配置（在本节点填写）</option>
                {claudeProfiles.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
              <small>第一版组织成员只支持 Claude 平台。</small>
            </label>
          </div>
          {profile ? (
            <section className="agent-reference" aria-label="引用的 Agent 配置">
              <div className="agent-reference-heading">
                <strong>{profile.name}</strong>
                <small>{profile.description || '未填写说明'}</small>
              </div>
              <div className="agent-reference-meta">
                <span>{profile.model || '平台默认模型'}</span>
                <span>{profile.permission_mode === 'full_auto' ? '全自动' : '逐次确认'}</span>
                <span>{profile.skill_ids?.length ?? 0} 个 Skill</span>
                <span>{profile.allow_questions ? '允许提问' : '禁止提问'}</span>
              </div>
              <pre className="agent-reference-prompt">{profile.prompt}</pre>
              <small className="muted">名片会在保存组织时根据 Agent 配置自动生成，无需手写。</small>
            </section>
          ) : (
            <>
              <div className="dialog-columns">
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
                <span>Prompt</span>
                <textarea
                  rows={8}
                  value={draft.prompt ?? ''}
                  onChange={(event) => update({ prompt: event.target.value })}
                  placeholder="描述职责、需要输入和产出；名片会从 Skill 与 Prompt 自动生成"
                />
              </label>
              <section className="picker-block">
                <div className="wf-section-label">绑定 Skill</div>
                <div className="picker-list">
                  {skills.map((skill) => (
                    <label key={skill.id} className="picker-item">
                      <input
                        type="checkbox"
                        checked={draft.skill_ids?.includes(skill.id) ?? false}
                        onChange={() => toggleSkill(skill.id)}
                      />
                      <span>
                        <strong>{skill.name}</strong>
                        <small>{skill.description || '未填写说明'}</small>
                      </span>
                    </label>
                  ))}
                  {!skills.length && <p className="muted">还没有可用的 Skill。</p>}
                </div>
              </section>
            </>
          )}
          <div className="dialog-columns">
            <label className="wf-field">
              <span>完成策略</span>
              <select
                value={draft.completion_mode}
                onChange={(event) =>
                  update({ completion_mode: event.target.value as AgentNode['completion_mode'] })
                }
              >
                <option value="confirm">本轮结束后等待验收</option>
                <option value="auto">自动验收并生效交接</option>
              </select>
            </label>
            <label className="wf-toggle-row">
              <input
                type="checkbox"
                checked={draft.allow_questions}
                onChange={(event) => update({ allow_questions: event.target.checked })}
              />
              <span>允许向用户提问</span>
            </label>
          </div>
        </div>
        <footer className="dialog-footer">
          <span className="muted">交接对象由连线定义，Agent 通过 handoff 工具自行选择下游</span>
          <div>
            <button type="button" onClick={onClose}>
              取消
            </button>
            <button type="submit" className="primary">
              <Check size={15} />
              应用
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
