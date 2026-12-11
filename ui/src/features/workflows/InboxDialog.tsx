// 展示需要处理的运行事项，并跳转到对应运行。
import {
  CircleAlert,
  ClipboardCheck,
  MessageCircleQuestion,
  RefreshCw,
  ShieldAlert,
  X,
} from 'lucide-react';
import type { InboxItem } from '../../api/inbox';
import { Modal } from '../../components/Modal';

const kindLabels: Record<string, string> = {
  request: '等待回答',
  review: '待确认',
  failed: '执行失败',
};

function itemIcon(item: InboxItem) {
  if (item.kind === 'review') return <ClipboardCheck size={17} />;
  if (item.kind === 'failed') return <CircleAlert size={17} />;
  if (item.request_kind === 'permission') return <ShieldAlert size={17} />;
  return <MessageCircleQuestion size={17} />;
}

function itemLabel(item: InboxItem): string {
  if (item.kind === 'request' && item.request_kind === 'permission') return '等待授权';
  return kindLabels[item.kind] ?? item.kind;
}

export function InboxDialog({
  items,
  loading,
  onRefresh,
  onOpenRun,
  onClose,
}: {
  items: InboxItem[];
  loading: boolean;
  onRefresh: () => Promise<void> | void;
  onOpenRun: (runId: string) => void;
  onClose: () => void;
}) {
  return (
    <Modal onClose={onClose} label="收件箱" className="workspace-dialog inbox-dialog">
      <header className="dialog-header">
        <div>
          <p className="muted">运行工作区 / 需要处理</p>
          <h2>收件箱</h2>
        </div>
        <div className="dialog-head-actions">
          <button
            type="button"
            className="icon-button"
            aria-label="刷新收件箱"
            title="刷新"
            onClick={() => void onRefresh()}
            disabled={loading}
          >
            <RefreshCw size={17} className={loading ? 'spin' : ''} />
          </button>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </div>
      </header>
      <div className="dialog-body">
        <div className="inbox-list">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`inbox-item ${item.kind}`}
              onClick={() => onOpenRun(item.run_id)}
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
                    new Date(item.created_at).toLocaleString('zh-CN'),
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </small>
                <span className="inbox-prompt">{item.prompt || '打开运行查看详情'}</span>
              </span>
            </button>
          ))}
          {!items.length && !loading && (
            <div className="panel-empty">
              <p>收件箱是空的。</p>
              <small>等待回答、待确认或失败的节点会出现在这里。</small>
            </div>
          )}
          {loading && !items.length && (
            <div className="panel-empty">
              <p>正在读取收件箱…</p>
            </div>
          )}
        </div>
      </div>
      <footer className="dialog-footer">
        <span className="muted">点击事项打开对应运行，回答或确认后从收件箱消失</span>
        <div>
          <button type="button" onClick={onClose}>
            关闭
          </button>
        </div>
      </footer>
    </Modal>
  );
}
