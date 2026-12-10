// 在弹窗中编辑节点连线的交接格式和 JSON Schema。
import { useEffect, useState, type FormEvent } from 'react';
import { Check, Trash2, X } from 'lucide-react';
import type { Edge as FlowEdge } from '@xyflow/react';
import { Modal } from '../../components/Modal';
import { defaultContract, type FlowEdgeData } from './model';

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
  const [format, setFormat] = useState(contract.format);
  const [schema, setSchema] = useState(
    contract.json_schema ? JSON.stringify(contract.json_schema, null, 2) : '',
  );
  const [error, setError] = useState('');

  useEffect(() => {
    const next = edge.data?.contract ?? defaultContract();
    setFormat(next.format);
    setSchema(next.json_schema ? JSON.stringify(next.json_schema, null, 2) : '');
    setError('');
  }, [edge.id, edge.data?.contract]);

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
    onApply({
      ...edge,
      data: { contract: { format, json_schema: jsonSchema } },
      label: format,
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
              onChange={(event) => setFormat(event.target.value as 'text' | 'json')}
            >
              <option value="text">文本（Markdown）</option>
              <option value="json">JSON</option>
            </select>
          </label>
          {format === 'json' && (
            <label className="wf-field">
              <span>JSON Schema（可选）</span>
              <textarea
                rows={12}
                className="code-input"
                value={schema}
                onChange={(event) => setSchema(event.target.value)}
                placeholder={'{\n  "type": "object",\n  "required": ["summary"]\n}'}
                spellCheck={false}
              />
            </label>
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
