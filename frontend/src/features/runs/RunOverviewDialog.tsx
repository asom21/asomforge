// 展示一次运行的节点总览，并跳转到各节点对话。
import { ChevronRight, X } from 'lucide-react';
import type { RunDetail } from '../../api/workflows';
import { Modal } from '../../components/Modal';
import { statusLabel } from './status';

export function RunOverviewDialog({
  detail,
  onClose,
  onSelectNode,
}: {
  detail: RunDetail;
  onClose: () => void;
  onSelectNode: (nodeRunId: string) => void;
}) {
  const pendingNode = detail.pending_question?.node_run_id;
  return (
    <Modal onClose={onClose} label="运行记录" className="workspace-dialog overview-dialog">
      <header className="dialog-header">
        <div>
          <p className="muted">运行详情 / 记录</p>
          <h2>运行记录</h2>
        </div>
        <div className="dialog-head-actions">
          <span className={`status-pill ${detail.run.status}`}>
            {statusLabel(detail.run.status)}
          </span>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </div>
      </header>
      <div className="dialog-body">
        <section className="overview-input">
          <span className="eyebrow">任务说明</span>
          <p>{detail.run.input}</p>
        </section>
        <section className="overview-list">
          {detail.nodes.map((node, index) => {
            const artifacts = detail.artifacts.filter(
              (artifact) => artifact.node_run_id === node.id,
            );
            return (
              <button
                key={node.id}
                type="button"
                className="overview-row"
                onClick={() => onSelectNode(node.id)}
              >
                <span className={`node-status-dot ${node.status}`} />
                <span className="overview-index">{String(index + 1).padStart(2, '0')}</span>
                <span className="overview-copy">
                  <strong>{node.name}</strong>
                  <small>
                    {statusLabel(node.status)} · {node.attempt_count} 次尝试 · {artifacts.length}{' '}
                    个产物
                  </small>
                </span>
                {pendingNode === node.id && <span className="overview-pending">待回答</span>}
                <ChevronRight size={16} />
              </button>
            );
          })}
        </section>
        {detail.run.error && (
          <div className="flow-banner error inset" role="alert">
            {detail.run.error}
          </div>
        )}
      </div>
      <footer className="dialog-footer">
        <span className="muted">选择节点查看它的节点对话与产物</span>
        <div>
          <button type="button" onClick={onClose}>
            关闭
          </button>
        </div>
      </footer>
    </Modal>
  );
}
