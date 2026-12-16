// 以弹窗查看一条协作边上的全部交接记录。
import { ArrowRight, X } from 'lucide-react';
import type { Handoff, RunDetail } from '../../api/runs';
import { Modal } from '../../components/Modal';
import { statusLabel } from './status';

export function HandoffDetailsDialog({
  detail,
  sourceNodeId,
  targetNodeId,
  onClose,
}: {
  detail: RunDetail;
  sourceNodeId: string;
  targetNodeId: string;
  onClose: () => void;
}) {
  const items = (detail.handoffs ?? []).filter(
    (item) => item.source_node_id === sourceNodeId && item.target_node_id === targetNodeId,
  );
  const nodeName = (id: string) =>
    detail.organization?.nodes.find((node) => node.id === id)?.name ?? id;
  const visitNo = (id: string) => detail.nodes.find((node) => node.id === id)?.visit_no;
  const sourceName = nodeName(sourceNodeId);
  const targetName = nodeName(targetNodeId);

  return (
    <Modal
      onClose={onClose}
      label={`${sourceName} 到 ${targetName} 的交接`}
      className="workspace-dialog handoff-dialog"
    >
      <header className="dialog-header">
        <div>
          <p className="muted">协作边交接记录</p>
          <h2 className="handoff-title">
            {sourceName} <ArrowRight size={16} /> {targetName}
          </h2>
        </div>
        <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
          <X size={19} />
        </button>
      </header>
      <div className="dialog-body">
        <div className="handoff-list">
          {items.map((item: Handoff) => {
            const sourceVisit = visitNo(item.source_node_run_id);
            const targetVisit = visitNo(item.target_node_run_id);
            return (
              <article key={item.id} className={`handoff-card ${item.status}`}>
                <div className="handoff-card-head">
                  <strong>
                    {sourceName}
                    {sourceVisit ? ` #${sourceVisit}` : ''}
                    <ArrowRight size={14} />
                    {targetName}
                    {targetVisit ? ` #${targetVisit}` : ''}
                  </strong>
                  <span className={`status-pill ${item.status}`}>{statusLabel(item.status)}</span>
                </div>
                <p className="handoff-summary">{item.summary}</p>
                {!!(item.inputs ?? []).length && (
                  <ul className="handoff-inputs">
                    {(item.inputs ?? []).map((input, index) => (
                      <li key={index}>{input}</li>
                    ))}
                  </ul>
                )}
                <small>
                  {item.created_at ? new Date(item.created_at).toLocaleString('zh-CN') : '—'}
                </small>
              </article>
            );
          })}
          {!items.length && <p className="muted">这条边还没有交接记录。</p>}
        </div>
      </div>
      <footer className="dialog-footer">
        <span className="muted">单条边每次运行默认最多 3 次交接，超出会暂停到收件箱确认</span>
        <div>
          <button type="button" onClick={onClose}>
            关闭
          </button>
        </div>
      </footer>
    </Modal>
  );
}
