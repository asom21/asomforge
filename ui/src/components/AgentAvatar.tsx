// 按 Agent 身份确定性生成柔和渐变头像与首字母。
import type { CSSProperties } from 'react';
import type { AgentNode } from '../api/organizations';

const PALETTE: [string, string][] = [
  ['#b08968', '#8c6a4f'],
  ['#7d9b76', '#5d7a57'],
  ['#7b8fa8', '#5c7089'],
  ['#a07b95', '#7e5c75'],
  ['#b89a63', '#947843'],
  ['#6f9c9c', '#4f7b7b'],
  ['#a88374', '#856356'],
  ['#8b916b', '#6a704d'],
  ['#b3847e', '#8e625d'],
];

function hash(seed: string): number {
  let value = 2166136261;
  for (let index = 0; index < seed.length; index += 1) {
    value ^= seed.charCodeAt(index);
    value = Math.imul(value, 16777619);
  }
  return Math.abs(value);
}

export function agentSeed(node: Pick<AgentNode, 'id' | 'profile_id'>): string {
  return node.profile_id || node.id;
}

export function agentPalette(seed: string): { from: string; to: string; solid: string } {
  const [from, to] = PALETTE[hash(seed) % PALETTE.length];
  return { from, to, solid: to };
}

function initialOf(name: string): string {
  const text = name.trim();
  if (!text) return 'A';
  const first = Array.from(text)[0];
  return /[a-z]/.test(first) ? first.toUpperCase() : first;
}

export function AgentAvatar({
  seed,
  name,
  size = 44,
}: {
  seed: string;
  name: string;
  size?: number;
}) {
  const palette = agentPalette(seed);
  const style: CSSProperties = {
    width: size,
    height: size,
    background: `linear-gradient(135deg, ${palette.from}, ${palette.to})`,
    fontSize: Math.round(size * 0.42),
  };
  return (
    <span className="agent-avatar" style={style} aria-hidden="true">
      {initialOf(name)}
    </span>
  );
}
