// 展示两个固定运行平台的检测结果，并打开对应设置弹窗。
import { useEffect, useState } from 'react';
import { LoaderCircle, RefreshCw, Settings2 } from 'lucide-react';
import { errorMessage } from '../../../api/client';
import { formatTime } from '../../../format';
import {
  platformsApi,
  type PlatformCatalog,
  type PlatformDetection,
  type PlatformId,
  type PlatformSettings,
} from '../../../api/platforms';
import { platformNames } from '../catalog';
import { PlatformEditor } from './PlatformEditor';

export function PlatformWorkspace({ onChanged }: { onChanged: () => void }) {
  const [catalog, setCatalog] = useState<PlatformCatalog | null>(null);
  const [detections, setDetections] = useState<Partial<Record<PlatformId, PlatformDetection>>>({});
  const [detectionErrors, setDetectionErrors] = useState<Partial<Record<PlatformId, string>>>({});
  const [selected, setSelected] = useState<PlatformId | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, refresh] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    async function load() {
      setLoading(true);
      setError('');
      setDetections({});
      setDetectionErrors({});
      try {
        const saved = await platformsApi.list();
        if (request.signal.aborted) return;
        setCatalog(saved);
        const found = await Promise.allSettled(
          saved.platforms.map((item) =>
            platformsApi.detect(item.platform, undefined, request.signal),
          ),
        );
        if (request.signal.aborted) return;
        const next: Partial<Record<PlatformId, PlatformDetection>> = {};
        const errors: Partial<Record<PlatformId, string>> = {};
        found.forEach((result, index) => {
          const id = saved.platforms[index].platform;
          if (result.status === 'fulfilled') next[id] = result.value;
          else errors[id] = errorMessage(result.reason);
        });
        setDetections(next);
        setDetectionErrors(errors);
      } catch (reason) {
        if (!request.signal.aborted) setError(errorMessage(reason));
      } finally {
        if (!request.signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => request.abort();
  }, [revision]);

  function updated(saved: PlatformSettings, detection?: PlatformDetection) {
    setDetections((current) => ({ ...current, [saved.platform]: detection }));
    setDetectionErrors((current) => ({ ...current, [saved.platform]: undefined }));
    setCatalog(
      (current) =>
        current && {
          ...current,
          platforms: current.platforms.map((item) =>
            item.platform === saved.platform ? saved : item,
          ),
        },
    );
    onChanged();
  }
  const settings = catalog?.platforms.find((item) => item.platform === selected);

  return (
    <section className="resource-panel" aria-label="运行平台列表" aria-busy={loading}>
      <div className="platform-toolbar">
        <p>Claude Code 与 Codex 使用各自的原生模型和认证</p>
        <button onClick={() => refresh((value) => value + 1)} disabled={loading}>
          {loading ? <LoaderCircle size={15} className="spin" /> : <RefreshCw size={15} />}
          {loading ? '检测中…' : '重新检测'}
        </button>
      </div>
      {error && (
        <div className="error-box page-error" role="alert">
          {error}
        </div>
      )}
      <div className="table-scroll">
        <table className="resource-table platform-table">
          <thead>
            <tr>
              <th scope="col">运行平台</th>
              <th scope="col">安装状态 / 版本</th>
              <th scope="col">原生模型</th>
              <th scope="col">最近试运行</th>
              <th scope="col" className="actions-column">
                操作
              </th>
            </tr>
          </thead>
          <tbody>
            {catalog?.platforms.map((item) => {
              const detection = detections[item.platform];
              const detectionError = detectionErrors[item.platform];
              const result = item.last_test;
              let installation = { status: 'idle', label: '待检测' };
              if (loading) installation = { status: 'idle', label: '检测中' };
              else if (detection?.available) installation = { status: 'passed', label: '已检测到' };
              else if (detectionError) installation = { status: 'failed', label: '检测失败' };
              else if (detection) installation = { status: 'failed', label: '未检测到' };
              return (
                <tr key={item.platform}>
                  <td>
                    <strong>{platformNames[item.platform]}</strong>
                    <small className="cell-subtext">
                      {item.revision ? `设置版本 r${item.revision}` : '尚未保存设置'}
                    </small>
                  </td>
                  <td>
                    <span className={`status ${installation.status}`}>
                      <i />
                      {installation.label}
                    </span>
                    <small className="cell-subtext" title={detectionError}>
                      {detection?.version || detectionError}
                    </small>
                  </td>
                  <td>
                    <span className="cell-ellipsis" title={item.default_model || detection?.model}>
                      {item.default_model || detection?.model || 'CLI 默认'}
                    </span>
                    <small className="cell-subtext">{detection?.provider}</small>
                  </td>
                  <td>
                    {result ? (
                      <>
                        <span className={`status ${result.status}`}>
                          <i />
                          {result.status === 'passed'
                            ? '试运行通过'
                            : result.status === 'limited'
                              ? '部分确认'
                              : '试运行未通过'}
                        </span>
                        <small className="cell-subtext">
                          {result.checked_at && formatTime(result.checked_at)}
                        </small>
                      </>
                    ) : (
                      <span className="muted">尚未试运行</span>
                    )}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="platform-action"
                      disabled={loading}
                      onClick={() => setSelected(item.platform)}
                    >
                      <Settings2 size={14} />
                      配置与试运行
                    </button>
                  </td>
                </tr>
              );
            })}
            {!catalog && (
              <tr>
                <td colSpan={5}>
                  <div className="table-empty" role="status">
                    {loading ? '正在读取平台配置…' : '平台配置读取失败'}
                  </div>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <footer className="table-pagination">
        <span>共 {catalog?.platforms.length ?? 0} 个固定平台</span>
        <span>自动检测 · 支持手动路径</span>
      </footer>
      {settings && (
        <PlatformEditor
          key={settings.platform}
          settings={settings}
          detection={detections[settings.platform]}
          onClose={() => setSelected(null)}
          onSaved={updated}
        />
      )}
    </section>
  );
}
