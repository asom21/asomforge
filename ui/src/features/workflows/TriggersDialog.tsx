// 管理某个项目的定时触发，展示间隔、模式和最近执行时间。
import { useEffect, useState } from 'react';
import { Clock, Pencil, Plus, Trash2, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { triggersApi, type Trigger } from '../../api/triggers';
import type { Workspace } from '../../api/workspaces';
import type { Workflow } from '../../api/workflows';
import { Modal } from '../../components/Modal';
import { TriggerEditor } from './TriggerEditor';

export function TriggersDialog({
  workspace,
  workflows,
  onClose,
}: {
  workspace: Workspace;
  workflows: Workflow[];
  onClose: () => void;
}) {
  const [triggers, setTriggers] = useState<Trigger[]>([]);
  const [editing, setEditing] = useState<Trigger | 'new' | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState<string | null>(null);

  async function refresh() {
    try {
      setTriggers(await triggersApi.list(workspace.id));
      setError('');
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, [workspace.id]);

  async function remove(trigger: Trigger) {
    if (!window.confirm(`删除定时任务“${trigger.name}”？运行记录会保留。`)) return;
    setDeleting(trigger.id);
    try {
      await triggersApi.remove(trigger.id);
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setDeleting(null);
    }
  }

  async function toggle(trigger: Trigger) {
    try {
      await triggersApi.update(trigger.id, {
        name: trigger.name,
        workspace_id: trigger.workspace_id,
        workflow_id: trigger.workflow_id,
        title: trigger.title,
        input: trigger.input,
        schedule_type: trigger.schedule_type,
        interval_minutes: trigger.interval_minutes,
        cron: trigger.cron,
        mode: trigger.mode,
        enabled: !trigger.enabled,
        revision: trigger.revision,
      });
      await refresh();
    } catch (reason) {
      setError(errorMessage(reason));
    }
  }

  async function saved() {
    setEditing(null);
    await refresh();
  }

  return (
    <>
      <Modal onClose={onClose} label="定时任务" className="workspace-dialog agent-manager-dialog">
        <header className="dialog-header">
          <div>
            <p className="muted">{workspace.name} / 自动运行</p>
            <h2>定时任务</h2>
          </div>
          <div className="dialog-head-actions">
            <button type="button" className="primary" onClick={() => setEditing('new')}>
              <Plus size={15} />
              新建定时任务
            </button>
            <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
              <X size={19} />
            </button>
          </div>
        </header>
        <div className="dialog-body">
          <p className="agent-manager-hint">
            应用运行期间按固定间隔或 cron 自动启动流程模板；每个任务也有本机 Webhook
            地址，可由脚本立即触发。应用停止时不会执行；重启后到期任务会补跑一次。
          </p>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
          <div className="agent-profile-list">
            {triggers.map((trigger) => {
              const workflow = workflows.find((item) => item.id === trigger.workflow_id);
              return (
                <article key={trigger.id} className="agent-profile-row trigger-row">
                  <div className="agent-profile-icon">
                    <Clock size={17} />
                  </div>
                  <div className="agent-profile-main">
                    <strong>{trigger.name}</strong>
                    <small>
                      {workflow?.name ?? '流程模板不存在'} ·{' '}
                      {trigger.schedule_type === 'cron'
                        ? `cron ${trigger.cron}`
                        : `每 ${trigger.interval_minutes} 分钟`}{' '}
                      · {trigger.mode === 'threaded' ? '沿用线程' : '新建对话'}
                    </small>
                    <small>
                      {trigger.last_run_at
                        ? `上次执行 ${new Date(trigger.last_run_at).toLocaleString('zh-CN')}`
                        : '尚未执行'}
                    </small>
                  </div>
                  <div className="agent-profile-meta">
                    <button
                      type="button"
                      role="switch"
                      aria-checked={trigger.enabled}
                      className={`enable-switch ${trigger.enabled ? 'on' : ''}`}
                      onClick={() => void toggle(trigger)}
                    >
                      <span />
                    </button>
                    <span>{trigger.enabled ? '已启用' : '已停用'}</span>
                  </div>
                  <div className="agent-profile-actions">
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`编辑 ${trigger.name}`}
                      title="编辑"
                      onClick={() => setEditing(trigger)}
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      type="button"
                      className="icon-button danger-icon"
                      aria-label={`删除 ${trigger.name}`}
                      title="删除"
                      disabled={deleting === trigger.id}
                      onClick={() => void remove(trigger)}
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </article>
              );
            })}
            {!triggers.length && !loading && (
              <div className="panel-empty">
                <p>还没有定时任务。</p>
                <small>选择一个流程模板和间隔，项目会按计划自动运行。</small>
              </div>
            )}
            {loading && !triggers.length && (
              <div className="panel-empty">
                <p>正在读取定时任务…</p>
              </div>
            )}
          </div>
        </div>
        <footer className="dialog-footer">
          <span className="muted">定时运行与手动运行使用相同的运行记录和对话线程</span>
          <div>
            <button type="button" onClick={onClose}>
              关闭
            </button>
          </div>
        </footer>
      </Modal>
      {editing && (
        <TriggerEditor
          workspaceId={workspace.id}
          workflows={workflows}
          trigger={editing === 'new' ? undefined : editing}
          onSaved={() => void saved()}
          onClose={() => setEditing(null)}
        />
      )}
    </>
  );
}
