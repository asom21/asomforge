// 展示跨工作区需要处理的运行事项，并跳转到对应运行画布。
import { useCallback, useEffect, useState } from 'react';
import {
  CircleAlert,
  ClipboardCheck,
  Gauge,
  MessageCircleQuestion,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { errorMessage } from '../../api/client';
import { formatTime } from '../../format';
import { inboxApi, type InboxItem } from '../../api/inbox';
import { SkeletonRows } from '../../components/SkeletonRows';

const kindLabels: Record<string, string> = {
  request: '等待回答',
  review: '待确认',
  limit: '已达上限',
  failed: '执行失败',
};

function itemIcon(item: InboxItem) {
  if (item.kind === 'limit') return <Gauge size={17} />;
  if (item.kind === 'review') return <ClipboardCheck size={17} />;
  if (item.kind === 'failed') return <CircleAlert size={17} />;
  if (item.request_kind === 'permission') return <ShieldAlert size={17} />;
  return <MessageCircleQuestion size={17} />;
}

function itemLabel(item: InboxItem): string {
  if (item.kind === 'request' && item.request_kind === 'permission') return '等待授权';
  return kindLabels[item.kind] ?? item.kind;
}

export function InboxPage({ onOpenRun }: { onOpenRun: (item: InboxItem) => void }) {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState<'all' | 'request' | 'review' | 'limit' | 'failed'>('all');

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const next = await inboxApi.list(undefined, signal);
      setItems(next);
      setError('');
    } catch (reason) {
      if (!signal?.aborted) setError(errorMessage(reason));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    const timer = window.setInterval(() => void load(controller.signal), 4000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [load]);

  const shown = filter === 'all' ? items : items.filter((item) => item.kind === filter);
  const counts = {
    request: items.filter((item) => item.kind === 'request').length,
    review: items.filter((item) => item.kind === 'review').length,
    limit: items.filter((item) => item.kind === 'limit').length,
    failed: items.filter((item) => item.kind === 'failed').length,
  };

  return (
    <div className="page-frame inbox-page">
      <header className="page-header">
        <div>
          <p className="eyebrow">收件箱</p>
          <h1>需要处理</h1>
          <p className="page-subtitle">汇总等待回答、等待验收、达到交接上限和失败的节点访问。</p>
        </div>
        <button type="button" onClick={() => void load()} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spin' : ''} />
          刷新
        </button>
      </header>
      {error && (
        <div className="flow-banner error" role="alert">
          {error}
        </div>
      )}
      <div className="inbox-filters" role="tablist">
        {(
          [
            ['all', `全部 ${items.length}`],
            ['request', `等待回答 ${counts.request}`],
            ['review', `待确认 ${counts.review}`],
            ['limit', `已达上限 ${counts.limit}`],
            ['failed', `失败 ${counts.failed}`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={filter === key}
            className={filter === key ? 'active' : ''}
            onClick={() => setFilter(key)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="inbox-list page-inbox-list">
        {shown.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`inbox-item ${item.kind}`}
            onClick={() => onOpenRun(item)}
          >
            <span className="inbox-icon">{itemIcon(item)}</span>
            <span className="inbox-main">
              <strong>
                {item.run_title}
                <em>{itemLabel(item)}</em>
              </strong>
              <small>
                {[
                  item.workspace_name || item.workspace_id,
                  item.node_name,
                  formatTime(item.created_at),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </small>
              <span className="inbox-prompt">{item.prompt || '打开运行查看详情'}</span>
            </span>
          </button>
        ))}
        {!shown.length && !loading && (
          <div className="panel-empty">
            <p>收件箱是空的。</p>
            <small>等待回答、待确认、达到交接上限或失败的节点会出现在这里。</small>
          </div>
        )}
        {loading && !items.length && (
          <div className="inbox-loading">
            <SkeletonRows rows={3} />
          </div>
        )}
      </div>
    </div>
  );
}
