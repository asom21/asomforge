// 在配置资源、表单值与保存请求之间转换数据。
import type { Draft, Kind, Resource } from '../../../api/client';

export type FormKind = Extract<Kind, 'skills' | 'prompts'>;

export interface Values {
  name: string;
  description: string;
  content: string;
}

export function initialValues(kind: FormKind, resource?: Resource): Values {
  const content = resource?.config?.content;
  const fallback =
    kind === 'skills'
      ? '---\nname: my-skill\ndescription: 描述这个 Skill 的用途\n---\n\n# 使用说明\n'
      : '';
  return {
    name: resource?.name || '',
    description: resource?.description || '',
    content: typeof content === 'string' ? content : fallback,
  };
}

export function makeDraft(values: Values, resource?: Resource): Draft {
  return {
    name: values.name,
    description: values.description,
    config: { content: values.content },
    revision: resource?.revision,
  };
}
