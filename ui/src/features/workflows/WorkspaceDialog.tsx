// 创建或编辑项目工作区，登记本地目录并支持桌面端选择文件夹。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, FolderOpen, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { workspacesApi, type Workspace } from '../../api/workspaces';
import { Modal } from '../../components/Modal';
import { selectDirectory, useDesktopAvailable } from '../../desktop';

export function WorkspaceDialog({
  workspace,
  onSaved,
  onClose,
}: {
  workspace?: Workspace | null;
  onSaved: (workspace: Workspace) => void;
  onClose: () => void;
}) {
  const desktop = useDesktopAvailable();
  const [name, setName] = useState(workspace?.name ?? '');
  const [rootPath, setRootPath] = useState(workspace?.root_path ?? '');
  const [picking, setPicking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setName(workspace?.name ?? '');
    setRootPath(workspace?.root_path ?? '');
    setError('');
  }, [workspace]);

  async function pickDirectory() {
    setPicking(true);
    try {
      const picked = await selectDirectory(rootPath);
      if (picked) setRootPath(picked);
    } finally {
      setPicking(false);
    }
  }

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
            revision: workspace.revision,
          })
        : await workspacesApi.create({ name: name.trim(), root_path: rootPath.trim() });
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
          <div className="wf-field">
            <span>项目目录</span>
            <div className="path-input-row">
              <input
                value={rootPath}
                aria-label="项目目录"
                onChange={(event) => setRootPath(event.target.value)}
                placeholder="本地项目目录的绝对路径"
                spellCheck={false}
              />
              {desktop && (
                <button
                  type="button"
                  className="path-pick-button"
                  onClick={() => void pickDirectory()}
                  disabled={picking}
                >
                  <FolderOpen size={15} />
                  {picking ? '选择中…' : '选择文件夹'}
                </button>
              )}
            </div>
            <small>
              git 项目中每个组织实例会独占一个稳定 worktree 和分支；非 git 目录只能安装一个实例。
            </small>
          </div>
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">独立对话直接在工作区根目录执行</span>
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
