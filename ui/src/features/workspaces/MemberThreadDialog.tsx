// 只读查看组织实例成员的持久节点对话线程。
import { useEffect, useState } from 'react';
import { Lock, X } from 'lucide-react';
import { errorMessage } from '../../api/client';
import { runsApi, type ConversationDetail } from '../../api/runs';
import { AgentAvatar } from '../../components/AgentAvatar';
import { Modal } from '../../components/Modal';
import { MessageBubble } from '../runs/MessageBubble';

export function MemberThreadDialog({
  conversationId,
  nodeName,
  seed,
  onClose,
}: {
  conversationId: string | null;
  nodeName: string;
  seed: string;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(!!conversationId);

  useEffect(() => {
    if (!conversationId) return;
    const controller = new AbortController();
    runsApi
      .conversation(conversationId, controller.signal)
      .then((next) => {
        setDetail(next);
        setError('');
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [conversationId]);

  return (
    <Modal
      onClose={onClose}
      label={`${nodeName} 的持久线程`}
      className="workspace-dialog thread-dialog"
    >
      <header className="dialog-header">
        <div className="thread-heading">
          <AgentAvatar seed={seed} name={nodeName} size={38} />
          <div>
            <p className="muted">成员持久线程 · 只读</p>
            <h2>{nodeName}</h2>
          </div>
        </div>
        <div className="dialog-head-actions">
          <span className="readonly-chip">
            <Lock size={12} /> 只读
          </span>
          <button type="button" className="icon-button" aria-label="关闭" onClick={onClose}>
            <X size={19} />
          </button>
        </div>
      </header>
      <div className="dialog-body node-detail-body">
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        {!conversationId && !loading && (
          <div className="panel-empty">
            <p>该成员还没有持久对话线程。</p>
            <small>第一次有运行激活该成员时会创建线程。</small>
          </div>
        )}
        {conversationId && loading && <p className="muted">正在读取持久线程…</p>}
        {detail && (
          <>
            <div className="thread-banner">
              <span>
                成员线程跨运行复用同一原生会话 · 共 {detail.conversation.message_count} 条消息
              </span>
              <small>{detail.conversation.session_id ? '已绑定原生会话' : '尚未绑定会话 ID'}</small>
            </div>
            <div className="message-list">
              {detail.messages.map((message) => (
                <MessageBubble key={message.id} message={message} />
              ))}
              {!detail.messages.length && <p className="muted">这个线程还没有消息。</p>}
            </div>
          </>
        )}
      </div>
      <footer className="dialog-footer">
        <span className="muted">节点线程只读；如需继续工作，请在组织实例中启动新任务</span>
        <div>
          <button type="button" onClick={onClose}>
            关闭
          </button>
        </div>
      </footer>
    </Modal>
  );
}
