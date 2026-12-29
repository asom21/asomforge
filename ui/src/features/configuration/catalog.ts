// 定义配置分类、平台名称和资源摘要的展示规则。
import { BookOpen, MessageSquareText, Puzzle, Terminal, type LucideIcon } from 'lucide-react';
import type { Category, Resource } from '../../api/client';
import type { PlatformId } from '../../api/platforms';

export const categories = [
  {
    key: 'skills',
    title: 'Skill',
    subtitle: '将经验与方法，整理为可复用的能力。',
    icon: BookOpen,
    hint: '导入 SKILL.md、Skill 目录或 ZIP，保留配套材料。',
  },
  {
    key: 'prompts',
    title: 'Prompt',
    subtitle: '沉淀清晰的指令，让每次协作有据可循。',
    icon: MessageSquareText,
    hint: '使用 {{变量名}} 标记输入变量；支持 Markdown、纯文本与本平台 JSON。',
  },
  {
    key: 'platforms',
    title: '运行平台',
    subtitle: '配置 Claude Code 与 Codex，模型与认证沿用各自的 CLI。',
    icon: Terminal,
    hint: '固定支持 Claude Code 和 Codex；自动发现，也可手动填写并试运行。',
  },
  {
    key: 'plugins',
    title: '插件',
    subtitle: '为流程预留可复用的扩展能力。',
    icon: Puzzle,
    hint: '插件安装与运行尚未实现；当前仅保留入口，后续承载可复用的能力包。',
  },
] satisfies { key: Category; title: string; subtitle: string; icon: LucideIcon; hint: string }[];

export const platformNames: Record<PlatformId, string> = {
  claude_code: 'Claude Code',
  codex: 'Codex',
};

export function summary(resource: Resource): string {
  if (resource.kind === 'skills') return String(resource.config.skill_name);
  return String(resource.config.content).replace(/\s+/g, ' ').slice(0, 90);
}
