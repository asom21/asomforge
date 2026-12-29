// 统一收件箱事项的中文标签文案，供列表与桌面通知共用。
export interface InboxLabelItem {
  kind: string;
  request_kind?: string | null;
}

export function inboxItemLabel(item: InboxLabelItem): string {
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
