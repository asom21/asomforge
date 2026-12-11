// 新建或编辑项目定时触发的运行内容、排期与 Webhook 地址。
import { useState, type FormEvent } from 'react';
import { Check, Copy, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { triggersApi, type Trigger, type TriggerDraft } from '../../api/triggers';
import type { Workflow } from '../../api/workflows';
import { Modal } from '../../components/Modal';

export function TriggerEditor({
  workspaceId,
  workflows,
  trigger,
  onSaved,
  onClose,
}: {
  workspaceId: string;
  workflows: Workflow[];
  trigger?: Trigger;
  onSaved: (trigger: Trigger) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<TriggerDraft>(() => ({
    name: trigger?.name ?? '',
    workspace_id: workspaceId,
    workflow_id: trigger?.workflow_id ?? workflows[0]?.id ?? '',
    title: trigger?.title ?? '',
    input: trigger?.input ?? '',
    schedule_type: trigger?.schedule_type ?? 'interval',
    interval_minutes: trigger?.interval_minutes ?? 60,
    cron: trigger?.cron ?? '',
    mode: trigger?.mode ?? 'fresh',
    enabled: trigger?.enabled ?? true,
    revision: trigger?.revision,
  }));
  const [saving, setSaving] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState('');
  const update = (patch: Partial<TriggerDraft>) => setDraft({ ...draft, ...patch });
  const webhookUrl = trigger?.webhook_token
    ? `${window.location.origin}/api/triggers/hooks/${trigger.webhook_token}`
    : '';

  async function copyWebhook() {
    try {
      await navigator.clipboard.writeText(webhookUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setError('复制失败，请手动选择地址');
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft.name.trim() || !draft.workflow_id || !draft.input.trim()) return;
    setSaving(true);
    setError('');
    try {
      const payload = {
        ...draft,
        name: draft.name.trim(),
        input: draft.input.trim(),
        cron: draft.cron.trim(),
      };
      const saved = trigger
        ? await triggersApi.update(trigger.id, payload)
        : await triggersApi.create({ ...payload, revision: undefined });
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
      label={trigger ? '编辑定时触发' : '新建定时触发'}
      className="workspace-dialog node-dialog"
    >
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">项目定时触发 / {trigger ? '编辑' : '新建'}</p>
            <h2>{trigger ? '编辑定时任务' : '新建定时任务'}</h2>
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
                placeholder="例如：每日巡检"
              />
            </label>
            <label className="wf-field">
              <span>流程模板</span>
              <select
                value={draft.workflow_id}
                onChange={(event) => update({ workflow_id: event.target.value })}
              >
                {workflows.map((workflow) => (
                  <option key={workflow.id} value={workflow.id}>
                    {workflow.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="dialog-columns">
            <label className="wf-field">
              <span>排期方式</span>
              <select
                value={draft.schedule_type}
                onChange={(event) =>
                  update({ schedule_type: event.target.value as Trigger['schedule_type'] })
                }
              >
                <option value="interval">固定间隔</option>
                <option value="cron">cron 表达式</option>
              </select>
              <small>应用运行期间检查；停止期间不执行。</small>
            </label>
            {draft.schedule_type === 'interval' ? (
              <label className="wf-field">
                <span>间隔（分钟）</span>
                <input
                  type="number"
                  min={1}
                  max={10080}
                  value={draft.interval_minutes}
                  onChange={(event) =>
                    update({ interval_minutes: Number(event.target.value) || 1 })
                  }
                />
              </label>
            ) : (
              <label className="wf-field">
                <span>cron 表达式</span>
                <input
                  value={draft.cron}
                  onChange={(event) => update({ cron: event.target.value })}
                  placeholder="*/30 9-18 * * 1-5"
                />
                <small>五段：分 时 日 月 周，按本机时间计算。</small>
              </label>
            )}
          </div>
          <div className="dialog-columns">
            <label className="wf-field">
              <span>对话方式</span>
              <select
                value={draft.mode}
                onChange={(event) => update({ mode: event.target.value as Trigger['mode'] })}
              >
                <option value="fresh">每次新建对话</option>
                <option value="threaded">沿用最近的对话线程</option>
              </select>
              <small>沿用线程时，对话会持续追加到同一节点线程。</small>
            </label>
            {webhookUrl && (
              <label className="wf-field">
                <span>Webhook 地址</span>
                <div className="webhook-row">
                  <input
                    readOnly
                    value={webhookUrl}
                    onFocus={(event) => event.currentTarget.select()}
                  />
                  <button type="button" onClick={() => void copyWebhook()}>
                    <Copy size={14} />
                    {copied ? '已复制' : '复制'}
                  </button>
                </div>
                <small>本机脚本 POST 该地址即可立即启动一次运行；停用时返回 409。</small>
              </label>
            )}
          </div>
          <label className="wf-field">
            <span>运行标题（可选）</span>
            <input
              value={draft.title}
              maxLength={120}
              onChange={(event) => update({ title: event.target.value })}
              placeholder="留空使用触发名称"
            />
          </label>
          <label className="wf-field">
            <span>任务说明</span>
            <textarea
              rows={6}
              value={draft.input}
              onChange={(event) => update({ input: event.target.value })}
              placeholder="描述定时任务每次要完成的目标"
            />
          </label>
          <label className="wf-toggle-row">
            <span>
              <strong>启用定时触发</strong>
              <small>关闭后保留配置，但不会再自动启动运行</small>
            </span>
            <input
              type="checkbox"
              checked={draft.enabled}
              onChange={(event) => update({ enabled: event.target.checked })}
            />
          </label>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">定时运行会创建正常 Run，可在运行记录中查看</span>
          <div>
            <button type="button" onClick={onClose} disabled={saving}>
              取消
            </button>
            <button
              type="submit"
              className="primary"
              disabled={saving || !draft.name.trim() || !draft.workflow_id || !draft.input.trim()}
            >
              <Check size={16} />
              {saving ? '保存中…' : '保存定时任务'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
