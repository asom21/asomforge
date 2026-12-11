// 渲染节点对话或独立聊天中的一条消息。
export interface BubbleMessage {
  id: string;
  role: 'system' | 'user' | 'assistant' | 'tool';
  content: string;
  tool_name?: string | null;
  tool_calls?: Record<string, unknown>[] | null;
}

function authorName(message: BubbleMessage): string {
  if (message.role === 'user') return '你';
  if (message.role === 'tool') return message.tool_name || '工具';
  return 'Agent';
}

export function MessageBubble({ message }: { message: BubbleMessage }) {
  const isTool = message.role === 'tool';
  const author = authorName(message);
  return (
    <article className={`message-bubble ${message.role}`}>
      <div className="message-meta">
        <span>{author}</span>
        {isTool && <small>工具结果</small>}
      </div>
      <div className="message-content">{message.content || '（空消息）'}</div>
      {!!message.tool_calls?.length && (
        <div className="tool-call-list">
          {message.tool_calls.map((call, index) => (
            <span key={String(call['id'] ?? index)} className="tool-call-chip">
              {String(call['name'] ?? '工具调用')}
            </span>
          ))}
        </div>
      )}
    </article>
  );
}
