// 渲染 Skill 与 Prompt 正文表单字段。
import type { ReactNode } from 'react';
import type { FormKind, Values } from './values';

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function ConfigurationFields({
  kind,
  values,
  set,
}: {
  kind: FormKind;
  values: Values;
  set: (key: keyof Values, value: string) => void;
}) {
  if (kind === 'skills') {
    return (
      <Field label="SKILL.md" hint="frontmatter 中的 name 与 description 会作为配置名称和说明。">
        <textarea
          className="code-input"
          value={values.content}
          onChange={(event) => set('content', event.target.value)}
          rows={16}
          spellCheck={false}
        />
      </Field>
    );
  }
  return (
    <Field label="指令正文" hint="使用 {{变量名}} 预留任务输入。">
      <textarea
        className="code-input"
        value={values.content}
        onChange={(event) => set('content', event.target.value)}
        rows={13}
        placeholder="例如：请分析 {{需求}}，输出实施建议。"
        spellCheck={false}
      />
    </Field>
  );
}
