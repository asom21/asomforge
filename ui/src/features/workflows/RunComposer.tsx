// 收集任务输入并启动一次 Workflow 运行。
import { useState, type FormEvent } from 'react';
import { Play, X } from 'lucide-react';
import type { RunSummary } from '../../api/workflows';
import { Modal } from '../../components/Modal';

export function RunComposer({
  workflowName,
  workspaceName,
  previousRuns,
  onClose,
  onStart,
}: {
  workflowName: string;
  workspaceName?: string;
  previousRuns: RunSummary[];
  onClose: () => void;
  onStart: (input: string, title: string, continueRunId?: string) => Promise<void>;
}) {
  const [title, setTitle] = useState('');
  const [input, setInput] = useState('');
  const [continueRunId, setContinueRunId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!input.trim()) {
      setError('请填写本次任务说明');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await onStart(input.trim(), title.trim(), continueRunId || undefined);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '启动失败，请重试');
      setBusy(false);
    }
  }

  return (
    <Modal onClose={onClose} label={`运行 ${workflowName}`}>
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">
              {workspaceName ? `${workspaceName} / ${workflowName}` : workflowName}
            </p>
            <h2>启动一次运行</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={20} />
          </button>
        </header>
        <div className="dialog-body">
          <label className="wf-field">
            <span>任务标题（可选）</span>
            <input
              value={title}
              maxLength={120}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="例如：增加登录功能"
            />
          </label>
          <label className="wf-field">
            <span>对话方式</span>
            <select
              value={continueRunId}
              onChange={(event) => setContinueRunId(event.target.value)}
            >
              <option value="">每次新建对话</option>
              {previousRuns.map((run) => (
                <option key={run.id} value={run.id}>
                  继续：{run.title}（{new Date(run.created_at).toLocaleString('zh-CN')}）
                </option>
              ))}
            </select>
            <small>沿用历史运行时会复用各节点的对话线程；默认每次运行新建线程。</small>
          </label>
          <label className="wf-field">
            <span>本次任务说明</span>
            <textarea
              rows={7}
              value={input}
              autoFocus
              onChange={(event) => setInput(event.target.value)}
              placeholder="描述目标、范围、验收条件和你希望 Agent 注意的信息"
            />
          </label>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">运行记录和产物保存在本机</span>
          <div>
            <button type="button" onClick={onClose} disabled={busy}>
              取消
            </button>
            <button type="submit" className="primary" disabled={busy}>
              <Play size={15} />
              {busy ? '启动中…' : '开始运行'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
