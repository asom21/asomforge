// 编辑 Skill 与 Prompt 配置，处理保存和未保存内容提醒。
import { useEffect, useState, type FormEvent } from 'react';
import { File, Save, X } from 'lucide-react';
import { api, errorMessage, type Resource } from '../../api/client';
import { Modal } from '../../components/Modal';
import { ConfigurationFields, Field } from './forms/ConfigurationFields';
import { initialValues, makeDraft, type FormKind } from './forms/values';
import { categories } from './catalog';

export function ResourceEditor({
  kind,
  resource,
  onClose,
  onSaved,
}: {
  kind: FormKind;
  resource?: Resource;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [values, setValues] = useState(() => initialValues(kind, resource));
  const [baseline] = useState(() => JSON.stringify(values));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [files, setFiles] = useState<{ path: string; size: number }[]>([]);
  const dirty = JSON.stringify(values) !== baseline;
  const title = categories.find((item) => item.key === kind)!.title;
  const promptVariables = [
    ...new Set([...values.content.matchAll(/{{\s*([A-Za-z_]\w*)\s*}}/g)].map((match) => match[1])),
  ];
  useEffect(() => {
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (dirty) event.preventDefault();
    };
    window.addEventListener('beforeunload', beforeUnload);
    return () => window.removeEventListener('beforeunload', beforeUnload);
  }, [dirty]);
  useEffect(() => {
    if (resource && kind === 'skills') {
      api
        .files(resource.id)
        .then(setFiles)
        .catch((error) => setError(errorMessage(error)));
    }
  }, [resource, kind]);
  const close = () => {
    if (!busy && (!dirty || window.confirm('放弃未保存的修改？'))) onClose();
  };
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.save(kind, makeDraft(values, resource), resource?.id);
      onSaved();
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      onClose={close}
      className={`editor-dialog ${kind === 'skills' ? 'skill-editor-dialog' : ''}`}
      label={`${resource ? '编辑' : '新建'} ${title}`}
    >
      <header className="dialog-header">
        <div>
          <p className="muted">{title} / 本地配置</p>
          <h2>{resource ? '编辑配置' : '新建配置'}</h2>
        </div>
        <button className="icon-button" aria-label="关闭编辑" onClick={close} disabled={busy}>
          <X size={20} />
        </button>
      </header>
      <form onSubmit={save}>
        <div className="dialog-body">
          {kind !== 'skills' && (
            <>
              <Field label="名称">
                <input
                  required
                  maxLength={160}
                  value={values.name}
                  onChange={(event) => setValues({ ...values, name: event.target.value })}
                  placeholder={`为这份 ${title} 配置命名`}
                  autoFocus
                />
              </Field>
              <Field label="说明（可选）">
                <input
                  value={values.description}
                  onChange={(event) => setValues({ ...values, description: event.target.value })}
                  placeholder="记录用途，方便之后选用"
                />
              </Field>
            </>
          )}
          <div className="section-label">
            <h3>配置内容</h3>
          </div>
          <ConfigurationFields
            kind={kind}
            values={values}
            set={(key, value) => setValues({ ...values, [key]: value })}
          />
          {kind === 'prompts' && (
            <div className="prompt-variable-preview" aria-live="polite">
              <span>正文变量</span>
              {promptVariables.length ? (
                promptVariables.map((variable) => <code key={variable}>{`{{${variable}}}`}</code>)
              ) : (
                <small>无</small>
              )}
            </div>
          )}
          {!!files.length && (
            <section className="file-list">
              <h3>包内文件</h3>
              {files.map((file) => (
                <div key={file.path}>
                  <File size={14} />
                  <code>{file.path}</code>
                  <small>{file.size} B</small>
                </div>
              ))}
            </section>
          )}
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">{dirty ? '有未保存的修改' : '配置保存在本机'}</span>
          <div>
            <button type="button" onClick={close} disabled={busy}>
              取消
            </button>
            <button className="primary" type="submit" disabled={busy}>
              <Save size={16} />
              {busy ? '保存中…' : '保存配置'}
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
