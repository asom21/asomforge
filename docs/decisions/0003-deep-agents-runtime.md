# ADR 0003：节点 Agent 运行时采用 Deep Agents

<!-- 记录节点内 Agent 运行时迁移到 Deep Agents、使用官方 Skill 与压缩能力的决策。 -->

- 状态：已被 [ADR 0005](./0005-cli-agent-control-plane.md) 取代；历史记录保留
- 日期：2026-12-04
- 影响范围：`runtimes/agent/`、Skill 加载、上下文压缩、结构化输出、后端依赖

## 背景

第一版节点内 Agent 使用 `langgraph.prebuilt.create_react_agent`，自行拼接 Skill 全文，并自研 `pre_model_hook` 做上下文压缩。LangGraph V1 已将 `create_react_agent` 标记废弃，且官方 Deep Agents 已提供 Skill 渐进加载、文件系统、摘要与结构化输出。平台定位是流程编排，不应重复实现 Agent 内部机制。

## 决策

- 节点 Agent 改用 LangChain Deep Agents 的 `create_deep_agent`，使用其工具循环、文件系统、摘要中间件和 Skills 渐进加载。
- 通过 HarnessProfile 关闭默认的 general-purpose 子 Agent：节点内不自主分派，子 Agent 内部过程不进入平台运行记录，且其 `ask_user` 恢复存在已知风险。
- 节点绑定的 Skill 包以只读文件写入 `StateBackend` 的 `/skills/` 虚拟目录，`FilesystemPermission` 拒绝写 `/skills/**`；模型只看到该节点绑定的 Skill，按需读取 `SKILL.md` 和附件。
- 上下文压缩改用 Deep Agents 内置摘要中间件，删除自研 `context.py`。
- JSON 交接契约通过 `response_format` 生成结构化结果，产物取 `structured_response`；文本契约仍取最终消息。
- 保留平台自有的 `ask_user` 工具、MCP/模型适配器和 Run/NodeRun/Attempt 运行记录。
- 新增 `deepagents` 依赖（同时引入 `langchain`、`google-genai` 等）。

## 后果

- 正面：Agent 循环、Skill 渐进加载、上下文压缩和结构化输出使用官方实现；节点运行时更短；废弃 API 警告消失。
- 代价：依赖体积增加；上下文压缩会在一次执行内移除较早消息，节点对话可能只保留压缩后的消息；Deep Agents 升级可能改变默认中间件行为，需要按版本验证。
- 外部契约：HTTP 接口与前端不变；OpenAPI 无新增字段。

## 备选方案

- 继续使用 `create_react_agent` 并自研 Skill 与压缩：控制力最高，但持续承担废弃 API 和自研成本。
- `create_agent` + 单独挂载 `SkillsMiddleware`：更轻，但需要在官方脚手架外自行补齐文件读取与中间件顺序。
- 全量保留 Deep Agents 默认子 Agent：能力更全，但违反“不默认自主分派”的边界并削弱运行记录的可追溯性。
- CrewAI：抽象偏应用级，会与平台自身的运行模型竞争，见 [ADR 0002](./0002-v1-execution-runtime.md)。
