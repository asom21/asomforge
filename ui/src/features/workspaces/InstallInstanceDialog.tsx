// 选择全局组织模板并安装为工作区的组织实例。
import { useState, type FormEvent } from 'react';
import { Check, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { instancesApi, type OrganizationInstance } from '../../api/instances';
import type { Organization } from '../../api/organizations';
import type { Workspace } from '../../api/workspaces';
import { Modal } from '../../components/Modal';

export function InstallInstanceDialog({
  workspace,
  organizations,
  onCreated,
  onClose,
}: {
  workspace: Workspace;
  organizations: Organization[];
  onCreated: (instance: OrganizationInstance) => void;
  onClose: () => void;
}) {
  const [organizationId, setOrganizationId] = useState(organizations[0]?.id ?? '');
  const [name, setName] = useState(organizations[0]?.name ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  function pickOrganization(nextId: string) {
    setOrganizationId(nextId);
    const organization = organizations.find((item) => item.id === nextId);
    if (organization) setName(organization.name);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!organizationId || !name.trim()) return;
    setBusy(true);
    setError('');
    try {
      const instance = await instancesApi.create({
        organization_id: organizationId,
        workspace_id: workspace.id,
        name: name.trim(),
      });
      onCreated(instance);
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  return (
    <Modal onClose={onClose} label="安装组织" className="workspace-dialog">
      <form onSubmit={(event) => void submit(event)}>
        <header className="dialog-header">
          <div>
            <p className="muted">工作区 / {workspace.name}</p>
            <h2>安装组织实例</h2>
          </div>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </header>
        <div className="dialog-body">
          {!organizations.length ? (
            <div className="panel-empty">
              <p>还没有组织模板。</p>
              <small>请先到「Agent 组织」创建成员和协作图，再回到工作区安装。</small>
            </div>
          ) : (
            <>
              <label className="wf-field">
                <span>组织模板</span>
                <select
                  value={organizationId}
                  onChange={(event) => pickOrganization(event.target.value)}
                >
                  {organizations.map((organization) => (
                    <option key={organization.id} value={organization.id}>
                      {organization.name} · r{organization.revision} · {organization.nodes.length}{' '}
                      位成员
                    </option>
                  ))}
                </select>
                <small>实例会固定当前组织版本，之后需要显式升级才会使用新版本。</small>
              </label>
              <label className="wf-field">
                <span>实例名称</span>
                <input
                  value={name}
                  maxLength={120}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="例如：后端交付组"
                />
                <small>同一工作区内实例名称不能重复。</small>
              </label>
              <p className="muted">
                git 工作区会为实例创建一个稳定的 worktree 和分支；非 git
                工作区只能安装一个实例并直接使用目录。
              </p>
            </>
          )}
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">成员会话与工作目录在实例存续期间持续复用</span>
          <div>
            <button type="button" onClick={onClose} disabled={busy}>
              取消
            </button>
            <button
              type="submit"
              className="primary"
              disabled={busy || !organizations.length || !name.trim()}
            >
              <Check size={15} />
              {busy ? '创建中…' : '安装组织'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
