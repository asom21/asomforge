// 提供运行、节点访问、交接和尝试状态的中文标签与活动判断。
import { nodeStatusLabels } from '../workflows/model';

const runStatusLabels: Record<string, string> = {
  running: '执行中',
  waiting_input: '等待回答',
  waiting_review: '待确认',
  waiting_limit: '已达上限',
  interrupted: '已中断',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
  proposed: '建议交接',
  pending: '等待生效',
  consumed: '已送达',
  handed_off: '已交接',
};

export function statusLabel(status: string): string {
  return runStatusLabels[status] ?? nodeStatusLabels[status] ?? status;
}

export function isActiveStatus(status: string): boolean {
  return (
    status === 'running' ||
    status === 'waiting_input' ||
    status === 'waiting_review' ||
    status === 'waiting_limit'
  );
}

export function isBusyStatus(status: string): boolean {
  return isActiveStatus(status) || status === 'interrupted';
}
