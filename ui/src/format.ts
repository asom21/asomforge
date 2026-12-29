// 提供界面统一的中文日期与时间显示格式。
export function formatTime(value?: string | null): string {
  return value ? new Date(value).toLocaleString('zh-CN') : '—';
}

export function formatDate(value?: string | null): string {
  return value ? new Date(value).toLocaleDateString('zh-CN') : '—';
}
