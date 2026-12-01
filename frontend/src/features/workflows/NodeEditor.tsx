// 在弹窗中编辑 Agent 节点的 Prompt、模型、Skill、MCP 和提问策略。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, Trash2, X } from 'lucide-react';
import type { Resource } from '../../api/client';
import type { AgentNode } from '../../api/workflows';
import { Modal } from '../../components/Modal';

export function NodeEditor({
  node,
  models,
  skills,
  mcps,
  prompts,
  onApply,
  onClose,
  onDelete,
}: {
  node: AgentNode;
  models: Resource[];
  skills: Resource[];
  mcps: Resource[];
  prompts: Resource[];
  onApply: (node: AgentNode) => void;
  onClose: () => void;
  onDelete: () => void;
}) {
  const [draft, setDraft] = useState(node);

  useEffect(() => {
    setDraft(node);
  }, [node]);

  const update = (patch: Partial<AgentNode>) => setDraft({ ...draft, ...patch });
  const toggle = (key: 'skill_ids' | 'mcp_ids', id: string) => {
    const current = draft[key] ?? [];
    update({
      [key]: current.includes(id) ? current.filter((value) => value !== id) : [...current, id],
    });
  };

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onApply(draft);
  }

  return (
    <Modal onClose={onClose} label="编辑 Agent 节点" className="workspace-dialog node-dialog">
      <form onSubmit={submit}>
        <header className="dialog-header">
          <div>
            <p className="muted">Agent 节点 / 本地配置</p>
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
              <span>模型连接</span>
              <select
                value={draft.model_id}
                onChange={(event) => update({ model_id: event.target.value })}
              >
                {models.map((model) => (
                  <option key={model.id} value={model.id}>
                    {model.name}
                  </option>
                ))}
              </select>
            </label>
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
              <small>开启后模型可以使用 ask_user 暂停等待回答</small>
            </span>
            <input
              type="checkbox"
              checked={draft.allow_questions}
              onChange={(event) => update({ allow_questions: event.target.checked })}
            />
          </label>
          <div className="picker-grid">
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
                        onChange={() => toggle('skill_ids', skill.id)}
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
            <section className="picker-block">
              <div className="wf-section-label">
                <h3>MCP</h3>
                <span>{draft.mcp_ids?.length ?? 0} 个</span>
              </div>
              {mcps.length ? (
                <div className="picker-list">
                  {mcps.map((mcp) => (
                    <label key={mcp.id} className="picker-item">
                      <input
                        type="checkbox"
                        checked={(draft.mcp_ids ?? []).includes(mcp.id)}
                        onChange={() => toggle('mcp_ids', mcp.id)}
                      />
                      <span>
                        <strong>{mcp.name}</strong>
                        <small>{mcp.description || '未填写说明'}</small>
                      </span>
                    </label>
                  ))}
                </div>
              ) : (
                <p className="muted">还没有可用的 MCP 配置。</p>
              )}
            </section>
          </div>
        </div>
        <footer className="dialog-footer">
          <span className="muted">修改先应用到画布，保存流程后才持久化</span>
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
