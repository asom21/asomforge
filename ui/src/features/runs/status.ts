// 提供运行、节点和尝试状态的中文标签。
import { nodeStatusLabels } from '../workflows/model';

const runStatusLabels: Record<string, string> = {
  running: '执行中',
  waiting_input: '等待回答',
  waiting_review: '待确认',
  interrupted: '已中断',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
};

export function statusLabel(status: string): string {
  return runStatusLabels[status] ?? nodeStatusLabels[status] ?? status;
}

export function isActiveStatus(status: string): boolean {
  return status === 'running' || status === 'waiting_input' || status === 'waiting_review';
}
