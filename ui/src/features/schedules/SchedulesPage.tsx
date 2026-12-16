// 展示跨工作区定时任务列表，支持创建、编辑、删除和复制 Webhook 地址。
import { useCallback, useEffect, useState } from 'react';
import { Clock, Copy, Pencil, Plus, Trash2 } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { instancesApi, type OrganizationInstance } from '../../api/instances';
import { schedulesApi, type ScheduledTask } from '../../api/schedules';
import { workspacesApi, type Workspace } from '../../api/workspaces';
import { ScheduleEditor } from './ScheduleEditor';

const lastLabels: Record<string, string> = {
  '': '尚未触发',
  started: '已启动运行',
  skipped: '已跳过',
  failed: '启动失败',
};

export function SchedulesPage() {
  const [tasks, setTasks] = useState<ScheduledTask[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [instances, setInstances] = useState<OrganizationInstance[]>([]);
  const [editing, setEditing] = useState<ScheduledTask | 'new' | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const [nextTasks, nextWorkspaces, nextInstances] = await Promise.all([
        schedulesApi.list(undefined, signal),
        workspacesApi.list(signal),
        instancesApi.list(undefined, signal),
      ]);
      setTasks(nextTasks);
      setWorkspaces(nextWorkspaces);
      setInstances(nextInstances);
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
    const timer = window.setInterval(() => void load(controller.signal), 10000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 3000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const workspaceName = (id: string) => workspaces.find((item) => item.id === id)?.name ?? id;
  const instanceName = (id: string) => {
    const instance = instances.find((item) => item.id === id);
    if (!instance) return '实例已删除';
    return `${workspaceName(instance.workspace_id)} / ${instance.name}`;
  };

  async function copyWebhook(task: ScheduledTask) {
    const url = `${window.location.origin}/api/schedules/hooks/${task.webhook_token}`;
    try {
      await navigator.clipboard.writeText(url);
      setNotice(`已复制 Webhook：${url}`);
    } catch {
      setNotice(url);
    }
  }

  async function remove(task: ScheduledTask) {
    if (!window.confirm(`删除定时任务“${task.name}”？已启动的运行不受影响。`)) return;
    try {
      await schedulesApi.remove(task.id);
      setTasks((current) => current.filter((item) => item.id !== task.id));
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  function scheduleText(task: ScheduledTask) {
    return task.schedule_type === 'cron'
      ? `cron · ${task.cron}`
      : `每 ${task.interval_minutes} 分钟`;
  }

  return (
    <div className="page-frame schedules-page">
      <header className="page-header">
        <div>
          <p className="eyebrow">定时任务</p>
          <h1>定时与 Webhook 触发</h1>
          <p className="page-subtitle">
            定时任务绑定组织实例的输入与排期；实例忙碌时本次触发会跳过并记录结果。
          </p>
        </div>
        <button
          type="button"
          className="primary"
          onClick={() => setEditing('new')}
          disabled={!instances.length}
          title={instances.length ? undefined : '请先在工作区安装组织实例'}
        >
          <Plus size={16} />
          新建定时任务
        </button>
      </header>
      {(error || notice) && (
        <div className={`flow-banner ${error ? 'error' : 'success'}`} role="status">
          {error || notice}
        </div>
      )}
      <div className="schedule-table">
        <div className="schedule-row schedule-head">
          <span>名称</span>
          <span>组织实例</span>
          <span>排期</span>
          <span>最近结果</span>
          <span>操作</span>
        </div>
        {tasks.map((task) => (
          <article key={task.id} className={`schedule-row ${task.enabled ? '' : 'disabled'}`}>
            <div className="schedule-name">
              <strong>{task.name}</strong>
              <small>{task.title || task.input.slice(0, 46)}</small>
              <em>{task.enabled ? '已启用' : '已停用'}</em>
            </div>
            <div className="schedule-instance">{instanceName(task.organization_instance_id)}</div>
            <div className="schedule-when">
              <span>
                <Clock size={13} /> {scheduleText(task)}
              </span>
            </div>
            <div className="schedule-result">
              <span className={`last-status ${task.last_status || 'none'}`}>
                {lastLabels[task.last_status] ?? task.last_status}
              </span>
              {task.last_run_at && (
                <small>{new Date(task.last_run_at).toLocaleString('zh-CN')}</small>
              )}
              {task.last_message && <small className="last-message">{task.last_message}</small>}
            </div>
            <div className="schedule-actions">
              <button
                type="button"
                className="icon-button"
                title="复制 Webhook 地址"
                aria-label="复制 Webhook 地址"
                onClick={() => void copyWebhook(task)}
              >
                <Copy size={15} />
              </button>
              <button
                type="button"
                className="icon-button"
                title="编辑"
                aria-label="编辑"
                onClick={() => setEditing(task)}
              >
                <Pencil size={15} />
              </button>
              <button
                type="button"
                className="icon-button danger-icon"
                title="删除"
                aria-label="删除"
                onClick={() => void remove(task)}
              >
                <Trash2 size={15} />
              </button>
            </div>
          </article>
        ))}
        {!tasks.length && !loading && (
          <div className="panel-empty">
            <p>还没有定时任务。</p>
            <small>
              绑定一个组织实例，按固定间隔或 cron 自动启动任务，并可使用本机 Webhook 立即触发。
            </small>
          </div>
        )}
        {loading && !tasks.length && (
          <div className="panel-empty">
            <p>正在读取定时任务…</p>
          </div>
        )}
      </div>
      {editing && (
        <ScheduleEditor
          task={editing === 'new' ? null : editing}
          workspaces={workspaces}
          instances={instances}
          onSaved={(saved) => {
            setTasks((current) => {
              if (current.some((item) => item.id === saved.id)) {
                return current.map((item) => (item.id === saved.id ? saved : item));
              }
              return [saved, ...current];
            });
            setEditing(null);
            setNotice('定时任务已保存');
          }}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}
