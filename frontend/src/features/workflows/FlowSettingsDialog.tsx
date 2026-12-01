// 在弹窗中编辑流程名称和说明。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, X } from 'lucide-react';
import { Modal } from '../../components/Modal';

export function FlowSettingsDialog({
  name,
  description,
  onApply,
  onClose,
}: {
  name: string;
  description: string;
  onApply: (name: string, description: string) => void;
  onClose: () => void;
}) {
  const [draftName, setDraftName] = useState(name);
  const [draftDescription, setDraftDescription] = useState(description);

  useEffect(() => {
    setDraftName(name);
    setDraftDescription(description);
  }, [name, description]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draftName.trim()) return;
    onApply(draftName.trim(), draftDescription);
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
              rows={6}
              value={draftDescription}
              onChange={(event) => setDraftDescription(event.target.value)}
              placeholder="记录这条链路解决什么问题"
            />
          </label>
        </div>
        <footer className="dialog-footer">
          <span className="muted">修改先应用到画布，保存流程后才持久化</span>
          <div>
            <button type="button" onClick={onClose}>
              取消
            </button>
            <button type="submit" className="primary" disabled={!draftName.trim()}>
              <Check size={16} />
              应用修改
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
