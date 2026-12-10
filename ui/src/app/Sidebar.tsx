// 展示配置分类导航与本地服务连接状态。
import { SlidersHorizontal } from 'lucide-react';
import type { Catalog, Category } from '../api/client';
import { categories } from '../features/configuration/catalog';

function countLabel(key: Category, catalog: Catalog | null): string {
  if (key === 'platforms') return '2';
  if (key === 'plugins') return '—';
  return String(catalog?.counts[key] ?? '—');
}

export function Sidebar({
  category,
  catalog,
  onSelect,
}: {
  category: Category;
  catalog: Catalog | null;
  onSelect: (category: Category) => void;
}) {
  return (
    <aside className="sidebar">
      <a className="brand" href="/" aria-label="AsomForge 首页">
        <img src="/favicon.svg" alt="" />
        <span>
          AsomForge<small>Agent 工作空间</small>
        </span>
      </a>
      <div className="nav-section-label">
        <SlidersHorizontal size={14} />
        配置中心
      </div>
      <nav aria-label="配置分类">
        {categories.map((item) => (
          <button
            key={item.key}
            aria-label={item.title}
            title={item.title}
            className={category === item.key ? 'active' : ''}
            aria-current={category === item.key ? 'page' : undefined}
            onClick={() => {
              onSelect(item.key);
            }}
          >
            <item.icon size={18} />
            <span>{item.title}</span>
            <small>{countLabel(item.key, catalog)}</small>
          </button>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <div>
          <span className={`connection-dot ${catalog ? '' : 'offline'}`} />
          {catalog ? '本地服务已连接' : '等待本地服务'}
        </div>
        <small>配置保存在本机</small>
        <span className="version-label">
          AsomForge <span>v0.1.0</span>
        </span>
      </div>
    </aside>
  );
}
