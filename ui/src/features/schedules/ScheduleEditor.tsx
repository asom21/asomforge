// 创建或编辑绑定组织实例的定时任务。
import { useState, type FormEvent } from 'react';
import { Check, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import type { OrganizationInstance } from '../../api/instances';
import { schedulesApi, type ScheduledTask } from '../../api/schedules';
import type { Workspace } from '../../api/workspaces';
import { Modal } from '../../components/Modal';

export function ScheduleEditor({
  task,
  workspaces,
  instances,
  onSaved,
  onClose,
}: {
  task: ScheduledTask | null;
  workspaces: Workspace[];
  instances: OrganizationInstance[];
  onSaved: (task: ScheduledTask) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(task?.name ?? '');
  const [instanceId, setInstanceId] = useState(
    task?.organization_instance_id ?? instances[0]?.id ?? '',
  );
  const [title, setTitle] = useState(task?.title ?? '');
  const [input, setInput] = useState(task?.input ?? '');
  const [scheduleType, setScheduleType] = useState<'interval' | 'cron'>(
    task?.schedule_type ?? 'interval',
  );
  const [intervalMinutes, setIntervalMinutes] = useState(task?.interval_minutes ?? 60);
  const [cron, setCron] = useState(task?.cron ?? '');
  const [enabled, setEnabled] = useState(task?.enabled ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const workspaceName = (id: string) => workspaces.find((item) => item.id === id)?.name ?? id;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim() || !instanceId || !input.trim()) {
      setError('请填写名称、组织实例和任务说明');
      return;
    }
    setBusy(true);
    setError('');
    const draft = {
      name: name.trim(),
      organization_instance_id: instanceId,
      title: title.trim(),
      input: input.trim(),
      schedule_type: scheduleType,
      interval_minutes: Math.max(1, Math.round(intervalMinutes)),
      cron: scheduleType === 'cron' ? cron.trim() : '',
      enabled,
      revision: task?.revision ?? null,
    };
    try {
      const saved = task
        ? await schedulesApi.update(task.id, draft)
        : await schedulesApi.create(draft);
      onSaved(saved);
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  return (
    <Modal
      onClose={onClose}
      label={task ? '编辑定时任务' : '新建定时任务'}
      className="workspace-dialog"
    >
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">定时任务</p>
            <h2>{task ? '编辑定时任务' : '新建定时任务'}</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body">
          <div className="dialog-columns">
            <label className="wf-field">
              <span>任务名称</span>
              <input
                value={name}
                maxLength={120}
                autoFocus
                onChange={(event) => setName(event.target.value)}
                placeholder="例如：每日构建检查"
              />
            </label>
            <label className="wf-field">
              <span>组织实例</span>
              <select value={instanceId} onChange={(event) => setInstanceId(event.target.value)}>
                {instances.map((instance) => (
                  <option key={instance.id} value={instance.id}>
                    {workspaceName(instance.workspace_id)} / {instance.name}
                  </option>
                ))}
              </select>
              <small>每次触发都会在这个实例上启动一次普通 Run。</small>
            </label>
          </div>
          <label className="wf-field">
            <span>运行标题（可选）</span>
            <input
              value={title}
              maxLength={120}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="留空则使用定时任务名称"
            />
          </label>
          <label className="wf-field">
            <span>任务说明</span>
            <textarea
              rows={4}
              value={input}
              onChange={(event) => setInput(event.target.value)}
              placeholder="描述每次触发要完成的任务"
            />
          </label>
          <div className="dialog-columns">
            <label className="wf-field">
              <span>排期类型</span>
              <select
                value={scheduleType}
                onChange={(event) => setScheduleType(event.target.value as 'interval' | 'cron')}
              >
                <option value="interval">固定间隔</option>
                <option value="cron">cron 表达式</option>
              </select>
            </label>
            {scheduleType === 'interval' ? (
              <label className="wf-field">
                <span>间隔（分钟）</span>
                <input
                  type="number"
                  min={1}
                  max={10080}
                  value={intervalMinutes}
                  onChange={(event) => setIntervalMinutes(Number(event.target.value))}
                />
              </label>
            ) : (
              <label className="wf-field">
                <span>cron（分 时 日 月 周）</span>
                <input
                  value={cron}
                  onChange={(event) => setCron(event.target.value)}
                  placeholder="例如：0 9 * * 1-5"
                  spellCheck={false}
                />
              </label>
            )}
          </div>
          <label className="wf-toggle-row">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => setEnabled(event.target.checked)}
            />
            <span>启用定时触发（应用运行期间生效）</span>
          </label>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">
            实例忙碌时跳过并记录；应用停止期间不执行，重启后到期补跑一次
          </span>
          <div>
            <button type="button" onClick={onClose} disabled={busy}>
              取消
            </button>
            <button type="submit" className="primary" disabled={busy}>
              <Check size={15} />
              {busy ? '保存中…' : '保存'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
