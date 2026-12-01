// 组织配置分类、表格操作以及资源编辑和测试弹窗。
import { useEffect, useState } from 'react';
import { ChevronRight, ShieldCheck, SlidersHorizontal } from 'lucide-react';
import {
  api,
  errorMessage,
  type Catalog,
  type Category,
  type Kind,
  type Resource,
} from '../api/client';
import { categories } from '../features/configuration/catalog';
import { CheckPanel } from '../features/configuration/CheckPanel';
import { ImportDialog } from '../features/configuration/ImportDialog';
import { ResourceEditor } from '../features/configuration/ResourceEditor';
import type { FormKind } from '../features/configuration/forms/values';
import { ResourceList } from '../features/configuration/ResourceList';
import { ModelConnectionEditor } from '../features/configuration/models/ModelConnectionEditor';
import { ModelCheckDialog } from '../features/configuration/models/ModelCheckDialog';
import { PlatformWorkspace } from '../features/configuration/platforms/PlatformWorkspace';
import { Sidebar } from './Sidebar';
import { ThemeToggle } from './ThemeToggle';

export function ConfigurationPage({ onOpenWorkspace }: { onOpenWorkspace: () => void }) {
  const [category, setCategory] = useState<Category>('mcp');
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [resources, setResources] = useState<Resource[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [revision, refresh] = useState(0);
  const [editor, setEditor] = useState<Resource | 'new' | null>(null);
  const [checking, setChecking] = useState<Resource | null>(null);
  const [importing, setImporting] = useState(false);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [toggling, setToggling] = useState<string[]>([]);
  const current = categories.find((item) => item.key === category)!;
  const Icon = current.icon;

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    Promise.all([
      api.catalog(),
      category === 'tools' || category === 'platforms'
        ? Promise.resolve([])
        : api.list(category, controller.signal),
    ])
      .then(([nextCatalog, rows]) => {
        if (controller.signal.aborted) return;
        setCatalog(nextCatalog);
        setResources(rows);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [category, revision]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(''), 3200);
    return () => clearTimeout(timer);
  }, [notice]);

  const update = () => refresh((value) => value + 1);

  async function remove(resource: Resource) {
    if (!window.confirm(`删除“${resource.name}”？本机保存的配置与对应私密值会一并移除。`)) return;
    setDeleting(resource.id);
    try {
      await api.delete(resource);
      setNotice('配置已删除');
      update();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setDeleting(null);
    }
  }

  async function toggleEnabled(resource: Resource) {
    setToggling((ids) => [...ids, resource.id]);
    try {
      const saved = await api.setEnabled(resource, !resource.enabled);
      setResources((items) => items.map((item) => (item.id === saved.id ? saved : item)));
      setNotice(`${saved.enabled ? '已启用' : '已停用'} ${saved.name}`);
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setToggling((ids) => ids.filter((id) => id !== resource.id));
    }
  }

  function selectCategory(next: Category) {
    setCategory(next);
    setResources([]);
    setEditor(null);
    setChecking(null);
    setImporting(false);
  }

  function saved() {
    setEditor(null);
    setNotice('配置已保存');
    update();
  }

  return (
    <div className="app-shell">
      <Sidebar category={category} catalog={catalog} onSelect={selectCategory} />
      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumbs">
            <SlidersHorizontal size={16} />
            <span>配置中心</span>
            <ChevronRight size={14} />
            <strong>{current.title}</strong>
          </div>
          <div className="topbar-actions">
            <button className="workspace-switch" onClick={onOpenWorkspace}>
              运行工作区
            </button>
            <ThemeToggle />
          </div>
        </header>
        <main className="configuration-main">
          <div className="page-heading">
            <h1>{current.title}配置</h1>
            <p>{current.subtitle}</p>
          </div>
          {error && (
            <div className="error-box page-error" role="alert">
              {error}
              <button className="text-button" onClick={update}>
                重试
              </button>
            </div>
          )}
          {category === 'tools' ? (
            <section className="tool-placeholder">
              <Icon size={30} />
              <h2>Tool 暂未开放</h2>
              <p>当前阶段先完成其他配置；Tool 目录已预留。</p>
            </section>
          ) : category === 'platforms' ? (
            <PlatformWorkspace onChanged={update} />
          ) : (
            <ResourceList
              key={category}
              kind={category}
              title={current.title}
              Icon={Icon}
              resources={resources}
              loading={loading}
              error={error}
              deleting={deleting}
              toggling={toggling}
              onEdit={setEditor}
              onCheck={setChecking}
              onDelete={(resource) => void remove(resource)}
              onToggle={(resource) => void toggleEnabled(resource)}
              onCreate={() => setEditor('new')}
              onImport={() => setImporting(true)}
              onRefresh={update}
            />
          )}
        </main>
      </div>
      {notice && (
        <div className="toast" role="status">
          <ShieldCheck size={16} />
          {notice}
        </div>
      )}
      {editor &&
        (category === 'models' ? (
          <ModelConnectionEditor
            resource={editor === 'new' ? undefined : editor}
            onClose={() => setEditor(null)}
            onSaved={saved}
          />
        ) : (
          <ResourceEditor
            kind={category as FormKind}
            resource={editor === 'new' ? undefined : editor}
            onClose={() => setEditor(null)}
            onSaved={saved}
          />
        ))}
      {checking &&
        (checking.kind === 'models' ? (
          <ModelCheckDialog
            resource={checking}
            onClose={() => setChecking(null)}
            onUpdated={update}
          />
        ) : (
          <CheckPanel resource={checking} onClose={() => setChecking(null)} onUpdated={update} />
        ))}
      {importing && (
        <ImportDialog
          kind={category as Kind}
          onClose={() => setImporting(false)}
          onUpdated={update}
        />
      )}
    </div>
  );
}
