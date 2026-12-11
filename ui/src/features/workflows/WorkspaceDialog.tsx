// 创建或编辑项目工作区，登记本地目录与隔离方式。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { workspacesApi, type Workspace } from '../../api/workspaces';
import { Modal } from '../../components/Modal';

export function WorkspaceDialog({
  workspace,
  onSaved,
  onClose,
}: {
  workspace?: Workspace | null;
  onSaved: (workspace: Workspace) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(workspace?.name ?? '');
  const [rootPath, setRootPath] = useState(workspace?.root_path ?? '');
  const [mode, setMode] = useState<'worktree' | 'shared'>(workspace?.mode ?? 'worktree');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setName(workspace?.name ?? '');
    setRootPath(workspace?.root_path ?? '');
    setMode(workspace?.mode ?? 'worktree');
    setError('');
  }, [workspace]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim() || !rootPath.trim()) return;
    setSaving(true);
    setError('');
    try {
      const saved = workspace
        ? await workspacesApi.update(workspace.id, {
            name: name.trim(),
            root_path: rootPath.trim(),
            mode,
            revision: workspace.revision,
          })
        : await workspacesApi.create({
            name: name.trim(),
            root_path: rootPath.trim(),
            mode,
          });
      onSaved(saved);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal onClose={onClose} label={workspace ? '编辑工作区' : '新建工作区'}>
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">项目工作区</p>
            <h2>{workspace ? '编辑工作区' : '登记本地项目'}</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={20} />
          </button>
        </header>
        <div className="dialog-body">
          <label className="wf-field">
            <span>工作区名称</span>
            <input
              value={name}
              maxLength={120}
              autoFocus
              onChange={(event) => setName(event.target.value)}
              placeholder="例如：AsomForge"
            />
          </label>
          <label className="wf-field">
            <span>项目目录</span>
            <input
              value={rootPath}
              onChange={(event) => setRootPath(event.target.value)}
              placeholder="本地项目目录的绝对路径"
              spellCheck={false}
            />
            <small>Agent 会在这个目录中执行；目录需要已经存在。</small>
          </label>
          <label className="wf-field">
            <span>工作区隔离</span>
            <select
              value={mode}
              onChange={(event) => setMode(event.target.value as 'worktree' | 'shared')}
            >
              <option value="worktree">Git worktree · 每次运行独立分支</option>
              <option value="shared">共享目录 · 所有运行直接写入项目</option>
            </select>
          </label>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">工作区是流程模板的运行位置</span>
          <div>
            <button type="button" onClick={onClose} disabled={saving}>
              取消
            </button>
            <button
              type="submit"
              className="primary"
              disabled={saving || !name.trim() || !rootPath.trim()}
            >
              <Check size={16} />
              {saving ? '保存中…' : workspace ? '保存修改' : '创建工作区'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
