// 在弹窗中编辑节点连线的交接格式、JSON Schema 和激活条件。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, Trash2, X } from 'lucide-react';
import type { Edge as FlowEdge } from '@xyflow/react';
import { Modal } from '../../components/Modal';
import { defaultContract, edgeLabel, type FlowEdgeData } from './model';

export function EdgeEditor({
  edge,
  onApply,
  onClose,
  onDelete,
}: {
  edge: FlowEdge<FlowEdgeData>;
  onApply: (edge: FlowEdge<FlowEdgeData>) => void;
  onClose: () => void;
  onDelete: () => void;
}) {
  const contract = edge.data?.contract ?? defaultContract();
  const condition = edge.data?.condition ?? null;
  const [format, setFormat] = useState(contract.format);
  const [schema, setSchema] = useState(
    contract.json_schema ? JSON.stringify(contract.json_schema, null, 2) : '',
  );
  const [conditional, setConditional] = useState(!!condition);
  const [field, setField] = useState(condition?.field ?? '');
  const [equals, setEquals] = useState(condition?.equals ?? '');
  const [error, setError] = useState('');

  useEffect(() => {
    const next = edge.data?.contract ?? defaultContract();
    const nextCondition = edge.data?.condition ?? null;
    setFormat(next.format);
    setSchema(next.json_schema ? JSON.stringify(next.json_schema, null, 2) : '');
    setConditional(!!nextCondition);
    setField(nextCondition?.field ?? '');
    setEquals(nextCondition?.equals ?? '');
    setError('');
  }, [edge.id, edge.data?.contract, edge.data?.condition]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    let jsonSchema: Record<string, unknown> | null = null;
    if (format === 'json' && schema.trim()) {
      try {
        jsonSchema = JSON.parse(schema) as Record<string, unknown>;
      } catch {
        setError('JSON Schema 格式不正确');
        return;
      }
    }
    const nextCondition =
      format === 'json' && conditional ? { field: field.trim(), equals: equals.trim() } : null;
    if (nextCondition && (!nextCondition.field || !nextCondition.equals)) {
      setError('请填写条件字段和期望值');
      return;
    }
    const nextContract = { format, json_schema: jsonSchema };
    onApply({
      ...edge,
      data: { contract: nextContract, condition: nextCondition },
      label: edgeLabel(nextContract, nextCondition),
    });
  }

  return (
    <Modal onClose={onClose} label="编辑交接连线" className="workspace-dialog edge-dialog">
      <form onSubmit={submit}>
        <header className="dialog-header">
          <div>
            <p className="muted">交接连线 / 本地配置</p>
            <h2>
              {edge.source} → {edge.target}
            </h2>
          </div>
          <div className="dialog-head-actions">
            <button
              type="button"
              className="icon-button danger-icon"
              aria-label="删除连线"
              title="删除连线"
              onClick={onDelete}
            >
              <Trash2 size={17} />
            </button>
            <button type="button" className="icon-button" aria-label="取消" onClick={onClose}>
              <X size={19} />
            </button>
          </div>
        </header>
        <div className="dialog-body">
          <label className="wf-field">
            <span>产物格式</span>
            <select
              value={format}
              onChange={(event) => {
                const next = event.target.value as 'text' | 'json';
                setFormat(next);
                if (next === 'text') setConditional(false);
              }}
            >
              <option value="text">文本（Markdown）</option>
              <option value="json">JSON</option>
            </select>
            <small>同一节点的多条出边必须使用相同格式；条件激活只支持 JSON 产物。</small>
          </label>
          {format === 'json' && (
            <label className="wf-field">
              <span>JSON Schema（可选）</span>
              <textarea
                rows={10}
                className="code-input"
                value={schema}
                onChange={(event) => setSchema(event.target.value)}
                placeholder={'{\n  "type": "object",\n  "required": ["summary"]\n}'}
                spellCheck={false}
              />
            </label>
          )}
          {format === 'json' && (
            <label className="wf-toggle-row">
              <span>
                <strong>按上游 JSON 字段激活</strong>
                <small>字段值等于期望值时这条边才激活；关闭时始终激活。</small>
              </span>
              <input
                type="checkbox"
                checked={conditional}
                onChange={(event) => setConditional(event.target.checked)}
              />
            </label>
          )}
          {format === 'json' && conditional && (
            <div className="dialog-columns">
              <label className="wf-field">
                <span>字段路径</span>
                <input
                  value={field}
                  maxLength={120}
                  onChange={(event) => setField(event.target.value)}
                  placeholder="status 或 result.ok"
                />
              </label>
              <label className="wf-field">
                <span>期望值</span>
                <input
                  value={equals}
                  maxLength={200}
                  onChange={(event) => setEquals(event.target.value)}
                  placeholder="ok"
                />
                <small>布尔写 true / false，数字和文本按字符串比较。</small>
              </label>
            </div>
          )}
          {error && (
            <div className="error-box" role="alert">
              {error}
            </div>
          )}
          <p className="muted dialog-note">
            平台只校验结构；下游节点接收这份正式产物，不接收上游完整对话。
          </p>
        </div>
        <footer className="dialog-footer">
          <span className="muted">修改先应用到画布，保存流程后才持久化</span>
          <div>
            <button type="button" onClick={onClose}>
              取消
            </button>
            <button type="submit" className="primary">
              <Check size={16} />
              应用修改
            </button>
          </div>
        </footer>
      </form>
    </Modal>
  );
}
