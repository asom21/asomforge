// 封装桌面外壳注入的 pywebview 桥，并在浏览器模式下安全降级。
import { useSyncExternalStore } from 'react';

export interface DesktopApi {
  select_directory(initial?: string): Promise<string | null>;
  open_in_explorer(path: string): Promise<boolean>;
  notify(title: string, body: string): Promise<void>;
  get_autostart(): Promise<boolean>;
  set_autostart(enabled: boolean): Promise<boolean>;
}

export interface InboxNotice {
  title: string;
  body: string;
}

export interface InboxNoticeItem {
  kind: string;
  request_kind?: string | null;
  workspace_name?: string;
  workspace_id?: string;
  node_name: string;
  run_title: string;
}

export interface BackgroundDocument {
  hidden: boolean;
  hasFocus(): boolean;
}

const bridgeMethods = [
  'select_directory',
  'open_in_explorer',
  'notify',
  'get_autostart',
  'set_autostart',
] as const;

const listeners = new Set<() => void>();
let available = false;
let watching = false;

export function bridgeFrom(host: unknown): DesktopApi | null {
  if (typeof host !== 'object' || host === null) return null;
  const pywebview = (host as { pywebview?: unknown }).pywebview;
  if (typeof pywebview !== 'object' || pywebview === null) return null;
  const api = (pywebview as { api?: unknown }).api;
  if (typeof api !== 'object' || api === null) return null;
  const methods = api as Record<string, unknown>;
  if (!bridgeMethods.every((name) => typeof methods[name] === 'function')) return null;
  return api as DesktopApi;
}

function currentBridge(): DesktopApi | null {
  return typeof window === 'undefined' ? null : bridgeFrom(window);
}

function refresh(): void {
  const next = currentBridge() !== null;
  if (next === available) return;
  available = next;
  listeners.forEach((listener) => listener());
}

function watch(): void {
  if (watching || typeof window === 'undefined') return;
  watching = true;
  window.addEventListener('pywebviewready', refresh);
  refresh();
}

// pywebview 可能在模块加载后才注入桥，因此加载时先注册就绪事件并做一次初始检查。
if (typeof window !== 'undefined') watch();

export function subscribeDesktop(listener: () => void): () => void {
  listeners.add(listener);
  watch();
  refresh();
  return () => {
    listeners.delete(listener);
  };
}

export function desktopAvailable(): boolean {
  return available;
}

export function useDesktopAvailable(): boolean {
  return useSyncExternalStore(subscribeDesktop, desktopAvailable, () => false);
}

export async function selectDirectory(initial: string): Promise<string | null> {
  const api = currentBridge();
  if (!api) return null;
  try {
    const picked = await api.select_directory(initial ?? '');
    return picked ? picked : null;
  } catch {
    return null;
  }
}

export async function openInExplorer(path: string): Promise<boolean> {
  const api = currentBridge();
  if (!api) return false;
  try {
    return Boolean(await api.open_in_explorer(path));
  } catch {
    return false;
  }
}

export async function notify(title: string, body: string): Promise<void> {
  const api = currentBridge();
  if (!api) return;
  try {
    await api.notify(title, body);
  } catch {
    // 通知失败不影响界面，静默忽略。
  }
}

export function artifactDirectory(dataDirectory: string, artifactPath: string): string {
  const base = dataDirectory.replace(/[\\/]+$/, '');
  const normalized = artifactPath.replace(/^\/+/, '');
  const separator = normalized.lastIndexOf('/');
  const directory = separator > 0 ? normalized.slice(0, separator) : '';
  return directory ? `${base}/${directory}` : base;
}

function noticeLabel(item: InboxNoticeItem): string {
  if (item.kind === 'request') {
    return item.request_kind === 'permission' ? '等待授权' : '等待回答';
  }
  switch (item.kind) {
    case 'review':
      return '待确认';
    case 'limit':
      return '已达上限';
    case 'failed':
      return '执行失败';
    default:
      return '待处理';
  }
}

export function collectNewInboxIds<T extends { id: string }>(
  seen: ReadonlySet<string>,
  items: readonly T[],
  baseline = false,
): T[] {
  if (baseline) return [];
  const known = new Set(seen);
  const fresh: T[] = [];
  for (const item of items) {
    if (known.has(item.id)) continue;
    known.add(item.id);
    fresh.push(item);
  }
  return fresh;
}

export function buildInboxNotice(item: InboxNoticeItem): InboxNotice {
  const workspace = item.workspace_name || item.workspace_id || '';
  return {
    title: `AsomForge · ${noticeLabel(item)}`,
    body: `工作区：${workspace} · 节点：${item.node_name} · 任务：${item.run_title}`,
  };
}

export function detectBackground(doc: BackgroundDocument): boolean {
  return doc.hidden || !doc.hasFocus();
}

export function appInBackground(): boolean {
  return typeof document !== 'undefined' && detectBackground(document);
}
