// 编辑单个平台的本机路径与默认模型，检测安装并执行可取消的真实试运行。
import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  CheckCircle2,
  CircleAlert,
  LoaderCircle,
  Play,
  RefreshCw,
  Save,
  Square,
  X,
} from 'lucide-react';
import { errorMessage } from '../../../api/client';
import {
  platformsApi,
  type PlatformDetection,
  type PlatformEvent,
  type PlatformSettings,
  type PlatformSettingsUpdate,
} from '../../../api/platforms';
import { Modal } from '../../../components/Modal';
import { platformNames } from '../catalog';
import { Field } from '../forms/ConfigurationFields';

function draftFrom(saved: PlatformSettings, detected?: PlatformDetection): PlatformSettingsUpdate {
  return {
    platform: saved.platform,
    revision: saved.revision,
    executable_path: saved.executable_path || detected?.executable_path || '',
    default_model: saved.default_model,
  };
}

function draftSignature(draft: PlatformSettingsUpdate): string {
  return JSON.stringify([draft.executable_path, draft.default_model]);
}

export function PlatformEditor({
  settings,
  detection,
  onClose,
  onSaved,
}: {
  settings: PlatformSettings;
  detection?: PlatformDetection;
  onClose: () => void;
  onSaved: (saved: PlatformSettings, detection?: PlatformDetection) => void;
}) {
  const [saved, setSaved] = useState(settings);
  const [draft, setDraft] = useState(() => draftFrom(settings, detection));
  const [baseline, setBaseline] = useState(() => draftSignature(draftFrom(settings, detection)));
  const [detected, setDetected] = useState(detection);
  const [detectionDraft, setDetectionDraft] = useState(() => draftSignature(draft));
  const [event, setEvent] = useState<PlatformEvent | null>(null);
  const [saving, setSaving] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  const detectionRequest = useRef<AbortController | null>(null);
  const dirty = draftSignature(draft) !== baseline;
  const pathChanged = draftSignature(draft) !== detectionDraft;
  const running = event?.status === 'running';
  const result = running ? null : (event ?? saved.last_test);
  const platform = settings.platform;
  const name = platformNames[platform];
  const listId = `models-${platform}`;

  useEffect(
    () => () => {
      controller.current?.abort();
      detectionRequest.current?.abort();
    },
    [],
  );
  useEffect(() => {
    const guard = (event: BeforeUnloadEvent) => {
      if (dirty) event.preventDefault();
    };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);

  function close() {
    if (!saving && (!dirty || window.confirm('放弃未保存的修改？'))) onClose();
  }
  function updateField(key: 'executable_path' | 'default_model', value: string) {
    setDraft((current) => ({ ...current, [key]: value }));
    setEvent(null);
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const next = await platformsApi.save(platform, draft);
      const nextDraft = draftFrom(next);
      setSaved(next);
      setDraft(nextDraft);
      setBaseline(draftSignature(nextDraft));
      setEvent(null);
      onSaved(next, pathChanged ? undefined : detected);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSaving(false);
    }
  }
  async function detect() {
    const request = new AbortController();
    detectionRequest.current = request;
    setDetecting(true);
    setError('');
    try {
      const found = await platformsApi.detect(platform, draft, request.signal);
      if (request.signal.aborted) return;
      setDetected(found);
      const next = {
        ...draft,
        executable_path: draft.executable_path || found.executable_path,
      };
      setDraft(next);
      setDetectionDraft(draftSignature(next));
    } catch (reason) {
      if (!request.signal.aborted) setError(errorMessage(reason));
    } finally {
      setDetecting(false);
      detectionRequest.current = null;
    }
  }
  async function test() {
    if (controller.current) return;
    const request = new AbortController();
    controller.current = request;
    setEvent({ status: 'running', message: '正在启动隔离试运行…' });
    setError('');
    try {
      await platformsApi.test(platform, request.signal, (next) => {
        if (request.signal.aborted) return;
        setEvent(next);
        if (next.status !== 'running' && next.persisted) {
          const updated = { ...saved, last_test: next };
          setSaved(updated);
          onSaved(updated, pathChanged ? undefined : detected);
        }
      });
    } catch (reason) {
      if (request.signal.aborted) setEvent(null);
      else {
        setEvent(null);
        setError(errorMessage(reason));
      }
    } finally {
      controller.current = null;
    }
  }

  return (
    <Modal className="editor-dialog platform-dialog" label={`${name} 设置`} onClose={close}>
      <header className="dialog-header">
        <div>
          <p className="muted">运行平台</p>
          <h2>{name} 设置</h2>
        </div>
        <button className="icon-button" onClick={close} disabled={saving} aria-label="关闭平台设置">
          <X size={20} />
        </button>
      </header>
      <form onSubmit={save}>
        <div className="dialog-body">
          <div className="platform-detection">
            {detecting ? (
              <LoaderCircle className="spin" size={18} />
            ) : detected?.available && !pathChanged ? (
              <CheckCircle2 size={18} className="success-text" />
            ) : (
              <CircleAlert size={18} />
            )}
            <div>
              <strong>
                {pathChanged
                  ? '路径已修改，请重新检测'
                  : detected?.message || '填写路径后检测安装情况'}
                {!pathChanged && detected?.version && <small>{detected.version}</small>}
              </strong>
            </div>
            <button
              type="button"
              onClick={() => void detect()}
              disabled={detecting || saving || running}
            >
              <RefreshCw size={14} />
              检测路径
            </button>
          </div>
          {!pathChanged && detected?.model && (
            <div className="platform-model-summary">
              <span>CLI 当前模型</span>
              <strong>
                {detected.provider} · {detected.model}
              </strong>
            </div>
          )}
          <fieldset className="platform-fields" disabled={detecting || saving || running}>
            <Field label={`${name} 可执行文件`}>
              <input
                value={draft.executable_path}
                onChange={(event) => updateField('executable_path', event.target.value)}
                placeholder="自动检测；也可以手动填写完整路径"
                spellCheck={false}
              />
            </Field>
            <Field label="默认模型" hint="留空时使用 CLI 自己的默认模型；节点可以单独覆盖。">
              <input
                value={draft.default_model}
                onChange={(event) => updateField('default_model', event.target.value)}
                placeholder="例如 opus / sonnet / gpt-6.1-sol"
                spellCheck={false}
                list={listId}
              />
              <datalist id={listId}>
                {(settings.models ?? []).map((model) => (
                  <option key={model} value={model} />
                ))}
              </datalist>
            </Field>
          </fieldset>
          {event?.status === 'running' && (
            <div className="platform-test-result" role="status">
              <LoaderCircle size={18} className="spin" />
              {event.message}
            </div>
          )}
          {result && (
            <div className={`platform-test-result ${result.status}`} role="status">
              {result.status === 'passed' ? <CheckCircle2 size={18} /> : <CircleAlert size={18} />}
              <div>
                <strong>{result.message}</strong>
                <small>
                  {result.version} · r{result.revision} · {result.duration_ms} ms
                  {!result.persisted ? ' · 配置已变化，结果未登记' : ''}
                </small>
                {(result.provider || result.model) && (
                  <small>
                    {result.provider} · {result.model}
                  </small>
                )}
              </div>
            </div>
          )}
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
        </div>
        <footer className="dialog-footer">
          <span className="muted">{dirty ? '有未保存的修改' : `设置版本 r${saved.revision}`}</span>
          <div>
            {running ? (
              <button type="button" onClick={() => controller.current?.abort()}>
                <Square size={14} />
                取消试运行
              </button>
            ) : (
              <button
                type="button"
                disabled={dirty || saving || detecting}
                onClick={() => void test()}
              >
                <Play size={14} />
                试运行
              </button>
            )}
            <button
              type="submit"
              className="primary"
              disabled={!dirty || saving || running || detecting}
            >
              {saving ? <LoaderCircle size={15} className="spin" /> : <Save size={15} />}保存设置
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
