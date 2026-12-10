// 在弹窗中编辑流程名称、说明、工作区路径和隔离方式。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, X } from 'lucide-react';
import { Modal } from '../../components/Modal';

export function FlowSettingsDialog({
  name,
  description,
  workspacePath,
  workspaceMode,
  onApply,
  onClose,
}: {
  name: string;
  description: string;
  workspacePath: string;
  workspaceMode: 'worktree' | 'shared';
  onApply: (
    name: string,
    description: string,
    workspacePath: string,
    workspaceMode: 'worktree' | 'shared',
  ) => void;
  onClose: () => void;
}) {
  const [draftName, setDraftName] = useState(name);
  const [draftDescription, setDraftDescription] = useState(description);
  const [draftPath, setDraftPath] = useState(workspacePath);
  const [draftMode, setDraftMode] = useState(workspaceMode);

  useEffect(() => {
    setDraftName(name);
    setDraftDescription(description);
    setDraftPath(workspacePath);
    setDraftMode(workspaceMode);
  }, [name, description, workspacePath, workspaceMode]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draftName.trim() || !draftPath.trim()) return;
    onApply(draftName.trim(), draftDescription, draftPath.trim(), draftMode);
  }

  return (
    <Modal onClose={onClose} label="流程设置" className="workspace-dialog settings-dialog">
      <form onSubmit={submit}>
        <header className="dialog-header">
          <div>
            <p className="muted">运行工作区 / 流程设置</p>
            <h2>编辑流程信息</h2>
          </div>
          <button type="button" className="icon-button" aria-label="取消" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body">
          <label className="wf-field">
            <span>流程名称</span>
            <input
              value={draftName}
              maxLength={120}
              autoFocus
              onChange={(event) => setDraftName(event.target.value)}
            />
          </label>
          <label className="wf-field">
            <span>流程说明</span>
            <textarea
              rows={4}
              value={draftDescription}
              onChange={(event) => setDraftDescription(event.target.value)}
              placeholder="记录这条链路解决什么问题"
            />
          </label>
          <label className="wf-field">
            <span>项目工作区</span>
            <input
              value={draftPath}
              onChange={(event) => setDraftPath(event.target.value)}
              placeholder="本地项目目录的绝对路径"
              spellCheck={false}
            />
            <small>每条流程绑定一个工作区；每次运行在该目录下创建隔离副本。</small>
          </label>
          <label className="wf-field">
            <span>工作区隔离</span>
            <select
              value={draftMode}
              onChange={(event) => setDraftMode(event.target.value as 'worktree' | 'shared')}
            >
              <option value="worktree">Git worktree · 每次运行独立分支</option>
              <option value="shared">共享目录 · 所有运行直接写入项目</option>
            </select>
          </label>
        </div>
        <footer className="dialog-footer">
          <span className="muted">修改先应用到画布，保存流程后才持久化</span>
          <div>
            <button type="button" onClick={onClose}>
              取消
            </button>
            <button
              type="submit"
              className="primary"
              disabled={!draftName.trim() || !draftPath.trim()}
            >
              <Check size={16} />
              应用修改
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
