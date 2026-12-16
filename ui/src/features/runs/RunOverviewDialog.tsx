// 展示一次运行的节点访问总览、交接统计，并跳转到各节点访问详情。
import { ChevronRight, X } from 'lucide-react';
import type { RunDetail } from '../../api/runs';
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
  const pendingNode = detail.pending_request?.node_run_id;
  const organizationName = detail.organization?.name ?? '组织运行';
  return (
    <Modal onClose={onClose} label="运行记录" className="workspace-dialog overview-dialog">
      <header className="dialog-header">
        <div>
          <p className="muted">运行详情 / {organizationName}</p>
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
        <div className="overview-stats">
          <span>{detail.nodes.length} 次节点激活</span>
          <span>
            {(detail.handoffs ?? []).filter((item) => item.status !== 'proposed').length} 次交接
          </span>
          <span>{detail.artifacts.length} 个产物</span>
          <span>{detail.messages.length} 条消息</span>
        </div>
        <section className="overview-list">
          {detail.nodes.map((node) => {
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
                <span className="overview-index">#{node.visit_no}</span>
                <span className="overview-copy">
                  <strong>{node.name}</strong>
                  <small>
                    {statusLabel(node.status)} · {node.attempt_count} 次尝试 · {artifacts.length}{' '}
                    个产物
                  </small>
                </span>
                {pendingNode === node.id && <span className="overview-pending">待回答</span>}
                {node.limit_pause && <span className="overview-pending">已达上限</span>}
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
        <span className="muted">选择节点访问查看它的消息、产出、交接与验收</span>
        <div>
          <button type="button" onClick={onClose}>
            关闭
          </button>
        </div>
      </footer>
    </Modal>
  );
}
