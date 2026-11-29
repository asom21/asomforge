// 渲染 Skill、Prompt 正文和 MCP 连接字段。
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
  values: v,
  set,
}: {
  kind: FormKind;
  values: Values;
  set: (key: keyof Values, value: string) => void;
}) {
  const input = (key: keyof Values, placeholder = '', required = false, type = 'text') => (
    <input
      value={v[key]}
      onChange={(event) => set(key, event.target.value)}
      placeholder={placeholder}
      required={required}
      type={type}
      autoComplete="off"
    />
  );
  const area = (key: keyof Values, rows = 4, placeholder = '') => (
    <textarea
      className="code-input"
      value={v[key]}
      onChange={(event) => set(key, event.target.value)}
      rows={rows}
      placeholder={placeholder}
      spellCheck={false}
    />
  );

  if (kind === 'skills') return <Field label="SKILL.md">{area('content', 16)}</Field>;
  if (kind === 'prompts') {
    return (
      <Field label="指令正文" hint="使用 {{变量名}} 预留任务输入。">
        {area('content', 13, '例如：请分析 {{需求}}，输出实施建议。')}
      </Field>
    );
  }

  return (
    <>
      <Field label="连接方式">
        <select value={v.transport} onChange={(event) => set('transport', event.target.value)}>
          <option value="stdio">stdio · 本地进程</option>
          <option value="http">Streamable HTTP</option>
          <option value="sse">SSE · 旧版传输</option>
        </select>
      </Field>
      {v.transport === 'stdio' ? (
        <>
          <Field label="启动命令" hint="填写可执行程序名或路径，不包含参数。">
            {input('command', '例如 npx', true)}
          </Field>
          <Field label="参数" hint="JSON 字符串数组，每个参数单独一项。">
            {area('args', 3, '["--flag"]')}
          </Field>
          <Field label="工作目录" hint="留空使用本地数据目录；相对路径也以该目录为起点。">
            {input('cwd', '可选：工作目录路径')}
          </Field>
          <Field label="环境变量" hint="JSON 对象。值存入私密文件；已有值留空表示保留。">
            {area('env', 4, '{"API_KEY": "…"}')}
          </Field>
        </>
      ) : (
        <>
          <Field label="服务地址">{input('url', 'https://example.com/mcp', true, 'url')}</Field>
          <Field label="请求头" hint="JSON 对象。值保存在私密文件，普通配置不回显。">
            {area('headers', 5)}
          </Field>
        </>
      )}
    </>
  );
}
