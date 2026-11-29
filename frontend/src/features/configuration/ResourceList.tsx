// 展示资源筛选、分页表格，以及编辑、启停、导入和测试操作。
import { useState, type FormEvent } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  Upload,
  type LucideIcon,
} from 'lucide-react';
import type { Kind, Resource } from '../../api/client';
import { summary } from './catalog';
import { Status } from './CheckPanel';

export function ResourceList({
  kind,
  title,
  Icon,
  resources,
  loading,
  error,
  deleting,
  toggling,
  onEdit,
  onCheck,
  onDelete,
  onToggle,
  onCreate,
  onImport,
  onRefresh,
}: {
  kind: Kind;
  title: string;
  Icon: LucideIcon;
  resources: Resource[];
  loading: boolean;
  error: string;
  deleting: string | null;
  toggling: string[];
  onEdit: (resource: Resource) => void;
  onCheck: (resource: Resource) => void;
  onDelete: (resource: Resource) => void;
  onToggle: (resource: Resource) => void;
  onCreate: () => void;
  onImport: () => void;
  onRefresh: () => void;
}) {
  const [query, setQuery] = useState('');
  const [enabled, setEnabled] = useState('all');
  const [filter, setFilter] = useState({ query: '', enabled: 'all' });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const checkable = kind === 'mcp' || kind === 'models';
  const rows = resources.filter(
    (resource) =>
      [resource.name, resource.description, summary(resource)]
        .join(' ')
        .toLowerCase()
        .includes(filter.query.trim().toLowerCase()) &&
      (filter.enabled === 'all' || resource.enabled === (filter.enabled === 'enabled')),
  );
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pageCount);

  function search(event: FormEvent) {
    event.preventDefault();
    setFilter({ query, enabled });
    setPage(1);
  }
  function reset() {
    setQuery('');
    setEnabled('all');
    setFilter({ query: '', enabled: 'all' });
    setPage(1);
  }

  return (
    <section className="resource-panel" aria-label={`${title} 列表`} aria-busy={loading}>
      <form className="filter-bar" onSubmit={search}>
        <label className="filter-field filter-keyword">
          <span>名称 / 关键词</span>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={`搜索 ${title} 配置`}
          />
        </label>
        <label className="filter-field">
          <span>启用状态</span>
          <select value={enabled} onChange={(event) => setEnabled(event.target.value)}>
            <option value="all">全部状态</option>
            <option value="enabled">已启用</option>
            <option value="disabled">已停用</option>
          </select>
        </label>
        <div className="filter-actions">
          <button className="primary" type="submit">
            <Search size={15} />
            搜索
          </button>
          <button type="button" onClick={reset}>
            重置
          </button>
        </div>
        <div className="management-actions">
          <button type="button" className="primary" onClick={onCreate}>
            <Plus size={16} />
            新增
          </button>
          <button type="button" onClick={onImport}>
            <Upload size={15} />
            导入
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="刷新列表"
            title="刷新列表"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={16} className={loading ? 'spin' : ''} />
          </button>
        </div>
      </form>
      <div className="table-scroll">
        <table className="resource-table">
          <thead>
            <tr>
              <th className="name-column" scope="col">
                名称
              </th>
              <th scope="col">
                {kind === 'skills' ? '描述' : kind === 'prompts' ? '指令摘要' : '连接配置'}
              </th>
              <th className="state-column" scope="col">
                启用状态
              </th>
              {checkable && (
                <th className="check-column" scope="col">
                  最近{kind === 'models' ? '测试' : '检查'}
                </th>
              )}
              <th className="date-column" scope="col">
                更新时间
              </th>
              <th className="actions-column" scope="col">
                操作
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.slice((currentPage - 1) * pageSize, currentPage * pageSize).map((resource) => {
              const busy = deleting === resource.id || toggling.includes(resource.id);
              const detail = kind === 'skills' ? resource.description : summary(resource);
              return (
                <tr key={resource.id}>
                  <td>
                    <button
                      className="name-link"
                      onClick={() => onEdit(resource)}
                      disabled={busy}
                      title={resource.name}
                    >
                      {resource.name}
                    </button>
                  </td>
                  <td>
                    <span className="cell-ellipsis" title={detail}>
                      {detail || '—'}
                    </span>
                  </td>
                  <td>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={resource.enabled}
                      aria-label={`启用 ${resource.name}`}
                      className={`enable-switch ${resource.enabled ? 'on' : ''}`}
                      disabled={busy}
                      onClick={() => onToggle(resource)}
                    >
                      <span />
                    </button>
                    <span className="switch-label">{resource.enabled ? '已启用' : '已停用'}</span>
                  </td>
                  {checkable && (
                    <td>
                      <Status check={resource.last_check} />
                    </td>
                  )}
                  <td className="date-cell">
                    {resource.updated_at
                      ? new Date(resource.updated_at).toLocaleDateString('zh-CN')
                      : '—'}
                  </td>
                  <td>
                    <div className="table-actions">
                      <button
                        className="text-button"
                        onClick={() => onEdit(resource)}
                        disabled={busy}
                      >
                        编辑
                      </button>
                      {checkable && (
                        <button
                          className="text-button"
                          onClick={() => onCheck(resource)}
                          disabled={busy}
                        >
                          {kind === 'models' ? '测试' : '检查'}
                        </button>
                      )}
                      <button
                        className="text-button delete-button"
                        onClick={() => onDelete(resource)}
                        disabled={busy}
                      >
                        {deleting === resource.id ? '删除中…' : '删除'}
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
            {!rows.length && (
              <tr>
                <td colSpan={checkable ? 6 : 5}>
                  <div className="table-empty" role="status">
                    {loading ? <LoaderCircle className="spin" size={24} /> : <Icon size={26} />}
                    <p>
                      {loading
                        ? '正在读取配置…'
                        : error
                          ? '读取失败，请刷新重试'
                          : resources.length
                            ? '没有符合条件的配置'
                            : `还没有 ${title} 配置`}
                    </p>
                    {!loading &&
                      !error &&
                      (resources.length ? (
                        <button onClick={reset}>清除筛选</button>
                      ) : (
                        <button onClick={onCreate}>新增配置</button>
                      ))}
                  </div>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <footer className="table-pagination">
        <span>
          共 {rows.length} 条
          {rows.length !== resources.length ? ` / 全部 ${resources.length} 条` : ''}
        </span>
        <div>
          <select
            aria-label="每页条数"
            value={pageSize}
            onChange={(event) => {
              setPageSize(Number(event.target.value));
              setPage(1);
            }}
          >
            {[10, 20, 50].map((size) => (
              <option key={size} value={size}>
                {size} 条 / 页
              </option>
            ))}
          </select>
          <button
            aria-label="上一页"
            className="icon-button"
            disabled={currentPage === 1}
            onClick={() => setPage(currentPage - 1)}
          >
            <ChevronLeft size={16} />
          </button>
          <span aria-live="polite">
            {currentPage} / {pageCount}
          </span>
          <button
            aria-label="下一页"
            className="icon-button"
            disabled={currentPage === pageCount}
            onClick={() => setPage(currentPage + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </footer>
    </section>
  );
}
