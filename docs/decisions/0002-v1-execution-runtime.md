# ADR 0002：第一版执行链路采用节点内 LangGraph 与 SQLite 运行记录

<!-- 记录第一版自执行 Agent、LangGraph 节点运行时与运行记录存储的决策。 -->

- 状态：已采纳并实现基础闭环；节点运行时已由 [ADR 0003](./0003-deep-agents-runtime.md) 更新
- 日期：2026-12-01
- 影响范围：执行引擎、运行记录、Workflow 存储、模型与 MCP 接入

## 背景

配置中心已闭环，下一步需要让用户在画布上组织 Agent 链路并实际运行。第一版不接入 Codex / DeepSeek Harness，由 AsomForge 自己执行 Agent。需要决定编排框架、运行记录存储、配置引用方式和并发模型。

## 决策

- 第一版由 AsomForge 自己执行 Agent：绑定大模型连接、Skill、MCP，使用节点自己的 Prompt。
- 不接入 Codex / DeepSeek Harness；不实现 A2A、外部 Agent、条件分支、循环、并行汇合、定时调度和自动崩溃恢复。
- 画布使用 React Flow；后端线性调度器推进节点；LangGraph 只放在单个 Agent 节点内部（2026-12-04 起改用 Deep Agents，见 [ADR 0003](./0003-deep-agents-runtime.md)），使用 `MultiServerMCPClient` 加载工具，人工暂停保留为 `ask_user`。
- Workflow 保存为 `doc/workflows/<id>.json`；Run/NodeRun/Attempt/Message/Artifact/Event 保存到 `doc/runs/runs.sqlite3`；LangGraph checkpointer 单独使用 `doc/runs/checkpoints.sqlite3`。
- 不引入 MySQL 或其他线上数据库。SQLite 适合个人本机、单后端进程；未来云端再通过仓储接口迁移 Postgres。
- Run 启动时把 Workflow 定义（节点、连线、位置、契约）保存为快照，运行画布和历史运行始终展示该快照；Skill/MCP/模型只记录 ID + revision，不保存资源正文。旧 Run 缺少快照时回退到当前 Workflow。
- 有活动 Run（`running` / `waiting_input`）时锁定对应 Workflow 的定义编辑和删除，Run 结束后恢复。
- 第一版不设并发上限、不排队；等待回答的 Run 暂停且不占执行资源，没有超时。
- MCP 工具由模型自行决定调用，自动执行，不做逐次审批；配置中心 Tool 分类继续不实现。

## 后果

- 正面：执行闭环可以完全本地运行；运行记录可查询、可追溯使用了哪些 revision；LangGraph 承担工具循环和人工暂停，减少自研编排代码；SQLite 无独立服务。
- 代价：旧 Run 在资源修改/删除后无法完整复现；活动运行期间不能编辑流程；MCP 工具自动执行存在副作用风险；不设并发上限可能触发供应商限流或本机资源压力；LangGraph checkpointer 与平台运行记录是两套状态，需要通过 thread_id 关联。
- 外部契约：现有配置中心接口不受影响；新增 Workflow/Run 接口和 SSE 事件。

## 备选方案

- 自研完整编排与 Agent 循环：控制力最高，但工具循环、暂停恢复和上下文压缩工作量明显更大。
- CrewAI 作为 Agent 核心：角色/任务抽象更偏快速原型，对人工介入、产物契约和多运行时控制不足。
- LangGraph 作为整个工作流引擎：会与平台 Run/NodeRun/Attempt 状态竞争，第一版线性链路不需要。
- MySQL/Postgres：对个人本机、单进程、单用户场景增加部署和运维成本，第一版无必要。
