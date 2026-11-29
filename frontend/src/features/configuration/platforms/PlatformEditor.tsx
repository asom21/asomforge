// 编辑单个平台的本机路径，检测安装并执行可取消的真实试运行。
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
  type PlatformCatalog,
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
    config_dir: saved.platform === 'codex' ? saved.config_dir || detected?.config_dir || '' : '',
    data_dir:
      saved.platform === 'deepseek_harness' ? saved.data_dir || detected?.data_dir || '' : '',
    cwd: saved.cwd,
  };
}

function pathsSignature(draft: PlatformSettingsUpdate): string {
  return JSON.stringify([draft.executable_path, draft.config_dir, draft.data_dir, draft.cwd]);
}

export function PlatformEditor({
  settings,
  detection,
  legacy,
  onClose,
  onSaved,
}: {
  settings: PlatformSettings;
  detection?: PlatformDetection;
  legacy: PlatformCatalog['legacy'];
  onClose: () => void;
  onSaved: (saved: PlatformSettings, detection?: PlatformDetection) => void;
}) {
  const [saved, setSaved] = useState(settings);
  const [draft, setDraft] = useState(() => draftFrom(settings, detection));
  const [detected, setDetected] = useState(detection);
  const [detectionDraft, setDetectionDraft] = useState(() => pathsSignature(draft));
  const [event, setEvent] = useState<PlatformEvent | null>(null);
  const [saving, setSaving] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  const detectionRequest = useRef<AbortController | null>(null);
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftFrom(saved));
  const pathsChanged = pathsSignature(draft) !== detectionDraft;
  const running = event?.status === 'running';
  const result = event && event.status !== 'running' ? event : saved.last_test;
  const platform = settings.platform;
  const name = platformNames[platform];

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
  function updateField(key: 'executable_path' | 'config_dir' | 'data_dir' | 'cwd', value: string) {
    setDraft((current) => ({ ...current, [key]: value }));
    setEvent(null);
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const next = await platformsApi.save(platform, draft);
      setSaved(next);
      setDraft(draftFrom(next));
      setEvent(null);
      onSaved(next, pathsChanged ? undefined : detected);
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
        config_dir: draft.config_dir || found.config_dir,
        data_dir: draft.data_dir || found.data_dir,
      };
      setDraft(next);
      setDetectionDraft(pathsSignature(next));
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
          onSaved(updated, pathsChanged ? undefined : detected);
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
            ) : detected?.available && !pathsChanged ? (
              <CheckCircle2 size={18} className="success-text" />
            ) : (
              <CircleAlert size={18} />
            )}
            <div>
              <strong>
                {pathsChanged
                  ? '路径已修改，请重新检测'
                  : detected?.message || '填写路径后检测安装情况'}
                {!pathsChanged && detected?.version && <small>{detected.version}</small>}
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
          {!pathsChanged && detected?.model && (
            <div className="platform-model-summary">
              <span>原生模型</span>
              <strong>
                {detected.provider} · {detected.model}
              </strong>
              {detected.protocol && <code>{detected.protocol}</code>}
            </div>
          )}
          <fieldset className="platform-fields" disabled={detecting || saving || running}>
            <Field label={platform === 'codex' ? 'Codex 可执行文件' : 'Harness CLI'}>
              <input
                value={draft.executable_path}
                onChange={(event) => updateField('executable_path', event.target.value)}
                placeholder="自动检测；也可以手动填写完整路径"
                spellCheck={false}
              />
            </Field>
            <Field label={platform === 'codex' ? 'Codex 配置目录' : 'Harness 数据目录'}>
              <input
                value={platform === 'codex' ? draft.config_dir : draft.data_dir}
                onChange={(event) =>
                  updateField(platform === 'codex' ? 'config_dir' : 'data_dir', event.target.value)
                }
                placeholder={platform === 'codex' ? '~/.codex' : '~/.dsh'}
                spellCheck={false}
              />
            </Field>
            <Field label="默认工作目录" hint="留空时由之后的 Agent 指定。">
              <input
                value={draft.cwd}
                onChange={(event) => updateField('cwd', event.target.value)}
                placeholder="可选：工作目录路径"
                spellCheck={false}
              />
            </Field>
            {platform === 'deepseek_harness' && (
              <p className="helper-note">
                试运行使用 headless Profile；桌面登录与 CLI API 凭据分别校验。
              </p>
            )}
            {!!legacy.length && (
              <details className="legacy-configs">
                <summary>发现 {legacy.length} 份旧版配置</summary>
                {legacy.map((item) => (
                  <div key={item.id}>
                    <span>
                      {item.name} · r{item.revision}
                    </span>
                    <button
                      type="button"
                      className="text-button"
                      onClick={() => {
                        setDraft({
                          ...draft,
                          executable_path: item.command || detected?.executable_path || '',
                          cwd: item.cwd || '',
                        });
                        setEvent(null);
                      }}
                    >
                      沿用路径
                    </button>
                  </div>
                ))}
              </details>
            )}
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
          <span className="muted">
            {dirty
              ? '有未保存的修改'
              : saved.revision
                ? `设置版本 r${saved.revision}`
                : '请先保存再试运行'}
          </span>
          <div>
            {running ? (
              <button type="button" onClick={() => controller.current?.abort()}>
                <Square size={14} />
                取消试运行
              </button>
            ) : (
              <button
                type="button"
                disabled={dirty || !saved.revision || saving || detecting}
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
