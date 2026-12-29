// 组装全局模块导航：收件箱、工作区、Agent 组织、定时任务与配置中心。
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ChevronsLeft,
  ChevronsRight,
  Clock,
  FolderOpen,
  Inbox as InboxIcon,
  SlidersHorizontal,
  Sparkles,
  Users,
} from 'lucide-react';
import { inboxApi } from '../api/inbox';
import {
  appInBackground,
  buildInboxNotice,
  collectNewInboxIds,
  desktopAvailable,
  notify,
} from '../desktop';
import { InboxPage } from '../features/inbox/InboxPage';
import { OrganizationsPage } from '../features/organizations/OrganizationsPage';
import { SchedulesPage } from '../features/schedules/SchedulesPage';
import { WorkspacePage } from '../features/workspaces/WorkspacePage';
import { ConfigurationPage } from './ConfigurationPage';
import { ThemeToggle } from './ThemeToggle';

type View = 'inbox' | 'workspace' | 'organizations' | 'schedules' | 'configuration';

const VIEWS: View[] = ['inbox', 'workspace', 'organizations', 'schedules', 'configuration'];

function readView(): View {
  const raw = new URLSearchParams(window.location.search).get('view') as View | null;
  return raw && VIEWS.includes(raw) ? raw : 'workspace';
}

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem('asomforge.navCollapsed') === '1';
  } catch {
    return false;
  }
}

export function App() {
  const [view, setView] = useState<View>(readView);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [inboxCount, setInboxCount] = useState(0);
  const inboxSeen = useRef<Set<string>>(new Set());
  const inboxNotified = useRef<Set<string>>(new Set());
  const inboxBaselined = useRef(false);

  const loadInbox = useCallback(async (signal?: AbortSignal) => {
    try {
      const items = await inboxApi.list(undefined, signal);
      setInboxCount(items.length);
      const baseline = !inboxBaselined.current;
      const fresh = collectNewInboxIds(inboxSeen.current, items, baseline);
      for (const item of items) inboxSeen.current.add(item.id);
      inboxBaselined.current = true;
      if (baseline || !desktopAvailable() || !appInBackground()) return;
      for (const item of fresh) {
        if (inboxNotified.current.has(item.id)) continue;
        inboxNotified.current.add(item.id);
        const notice = buildInboxNotice(item);
        void notify(notice.title, notice.body);
      }
    } catch {
      // 导航徽标失败不打断当前页面
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadInbox(controller.signal);
    const timer = window.setInterval(() => void loadInbox(controller.signal), 5000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [loadInbox]);

  function navigate(next: View, params: Record<string, string | undefined> = {}) {
    const url = new URL(window.location.href);
    url.search = '';
    url.searchParams.set('view', next);
    for (const [key, value] of Object.entries(params)) {
      if (value) url.searchParams.set(key, value);
    }
    window.history.replaceState(null, '', url);
    setView(next);
  }

  function toggleCollapsed() {
    setCollapsed((current) => {
      const next = !current;
      try {
        window.localStorage.setItem('asomforge.navCollapsed', next ? '1' : '0');
      } catch {
        // 存储不可用时仍保留本次会话的收起状态
      }
      return next;
    });
  }

  const navItems: { key: View; label: string; icon: typeof InboxIcon; badge?: number }[] = [
    { key: 'inbox', label: '收件箱', icon: InboxIcon, badge: inboxCount },
    { key: 'workspace', label: '工作区', icon: FolderOpen },
    { key: 'organizations', label: 'Agent 组织', icon: Users },
    { key: 'schedules', label: '定时任务', icon: Clock },
    { key: 'configuration', label: '配置中心', icon: SlidersHorizontal },
  ];

  return (
    <div className={`app-frame ${collapsed ? 'rail-collapsed' : ''}`}>
      <aside id="global-rail" className="global-rail" aria-label="主导航">
        <a
          className="brand-block"
          href="/"
          aria-label="AsomForge 首页"
          title={collapsed ? 'AsomForge' : undefined}
        >
          <span className="brand-mark">
            <Sparkles size={17} />
          </span>
          <span>
            AsomForge<small>Agent 组织与协作</small>
          </span>
        </a>
        <nav className="global-nav">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.key}
                type="button"
                className={`global-nav-item ${view === item.key ? 'active' : ''}`}
                aria-current={view === item.key ? 'page' : undefined}
                aria-label={item.label}
                title={collapsed ? item.label : undefined}
                onClick={() => navigate(item.key)}
              >
                <Icon size={17} />
                <span>{item.label}</span>
                {!!item.badge && (
                  <small key={item.badge} className="nav-badge">
                    {item.badge}
                  </small>
                )}
              </button>
            );
          })}
        </nav>
        <div className="global-rail-bottom">
          <button
            type="button"
            className="rail-collapse-button"
            aria-expanded={!collapsed}
            aria-controls="global-rail"
            aria-label={collapsed ? '展开侧边栏' : '收起侧边栏'}
            title={collapsed ? '展开侧边栏' : '收起侧边栏'}
            onClick={toggleCollapsed}
          >
            {collapsed ? <ChevronsRight size={17} /> : <ChevronsLeft size={17} />}
            <span>{collapsed ? '展开侧栏' : '收起侧栏'}</span>
          </button>
          <ThemeToggle />
        </div>
      </aside>
      <main className="app-main">
        {view === 'inbox' && (
          <InboxPage
            onOpenRun={(item) =>
              navigate('workspace', {
                workspace: item.workspace_id,
                instance: item.instance_id,
                run: item.run_id,
              })
            }
          />
        )}
        {view === 'workspace' && <WorkspacePage />}
        {view === 'organizations' && <OrganizationsPage />}
        {view === 'schedules' && <SchedulesPage />}
        {view === 'configuration' && <ConfigurationPage />}
      </main>
    </div>
  );
}
