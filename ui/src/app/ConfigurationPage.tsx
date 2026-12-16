// 管理配置中心分类切换、资源表格操作以及资源编辑和导入弹窗。
import { useEffect, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import {
  api,
  errorMessage,
  type Catalog,
  type Category,
  type Kind,
  type Resource,
} from '../api/client';
import { categories } from '../features/configuration/catalog';
import { ImportDialog } from '../features/configuration/ImportDialog';
import { ResourceEditor } from '../features/configuration/ResourceEditor';
import { ResourceList } from '../features/configuration/ResourceList';
import { PlatformWorkspace } from '../features/configuration/platforms/PlatformWorkspace';

function countLabel(key: Category, catalog: Catalog | null): string {
  if (key === 'platforms') return '2';
  if (key === 'plugins') return '—';
  return String(catalog?.counts[key] ?? '—');
}

export function ConfigurationPage() {
  const [category, setCategory] = useState<Category>('skills');
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [resources, setResources] = useState<Resource[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [loading, setLoading] = useState(true);
  const [revision, refresh] = useState(0);
  const [editor, setEditor] = useState<Resource | 'new' | null>(null);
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
      category === 'platforms' || category === 'plugins'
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
    if (!window.confirm(`删除“${resource.name}”？本机保存的配置会一并移除。`)) return;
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
    setImporting(false);
  }

  function saved() {
    setEditor(null);
    setNotice('配置已保存');
    update();
  }

  return (
    <div className="page-frame config-page">
      <header className="page-header">
        <div>
          <p className="eyebrow">配置中心</p>
          <h1>本地配置资源</h1>
          <p className="page-subtitle">
            保存 Skill、Prompt 与 Claude Code / Codex 平台配置；Agent 执行交给两个 CLI。
          </p>
        </div>
      </header>
      <div className="config-tabs" role="tablist" aria-label="配置分类">
        {categories.map((item) => {
          const TabIcon = item.icon;
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={category === item.key}
              className={`config-tab ${category === item.key ? 'active' : ''}`}
              onClick={() => selectCategory(item.key)}
            >
              <TabIcon size={16} />
              <span>{item.title}</span>
              <small>{countLabel(item.key, catalog)}</small>
            </button>
          );
        })}
      </div>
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
        {category === 'plugins' ? (
          <section className="resource-panel plugin-placeholder" aria-label="插件">
            <Icon size={30} />
            <span className="tag">规划中</span>
            <h2>插件能力尚未实现</h2>
            <p>{current.hint}</p>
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
            onDelete={(resource) => void remove(resource)}
            onToggle={(resource) => void toggleEnabled(resource)}
            onCreate={() => setEditor('new')}
            onImport={() => setImporting(true)}
            onRefresh={update}
          />
        )}
      </main>
      {notice && (
        <div className="toast" role="status">
          <ShieldCheck size={16} />
          {notice}
        </div>
      )}
      {editor && (
        <ResourceEditor
          kind={category as Kind}
          resource={editor === 'new' ? undefined : editor}
          onClose={() => setEditor(null)}
          onSaved={saved}
        />
      )}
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
