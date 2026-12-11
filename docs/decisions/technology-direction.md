# 技术路线

<!-- 记录已采用的技术方案、选择理由及后续待定事项。 -->

## 当前落地

AsomForge 采用 TypeScript 前端、Python 后端和本地文件，是个人本机运行的控制平面。后端按 `configuration/`、`agent/`、`workspace/`、`workflow/`、`trigger/`、`runner/`、`adapters/` 分模块，`server/routes/` 只负责 HTTP/SSE，`infrastructure/` 实现文件与平台设置存储，`main.py` 负责组装注入。

Agent 执行不在 AsomForge 内实现。Claude Code 通过 Claude Agent SDK 连接，Codex 通过 `codex app-server` 的 stdio JSON-RPC 连接；平台只负责启动会话、转发消息、保存运行时请求、接收回答和维护运行记录。

| 部分 | 已采用 | 说明 |
| --- | --- | --- |
| 界面 | React、TypeScript、Vite、React Flow | 画布、节点编辑、运行详情与配置表格 |
| 后端 | Python 3.12+、FastAPI、Pydantic | 边界结构校验与 HTTP/SSE 接口 |
| 配置存储 | JSON、Skill 目录 | Skill、Prompt 与平台设置保存在 doc/ 下 |
| 运行记录 | SQLite | `doc/runs/runs.sqlite3`；Run、NodeRun、Attempt、节点对话线程、独立对话回合、消息、请求、产物索引和事件 |
| Agent 配置 | JSON | `doc/agents/<id>.json`；节点引用后在 Run 启动时展开为固定快照 |
| 定时触发 | JSON + 进程内轮询 | `doc/triggers/<id>.json`；固定间隔或五段 cron 启动普通 Run，并提供本机 Webhook 入口，不引入外部调度服务 |
| 执行 | Claude Agent SDK、Codex app-server | 长连接会话、原生提问与权限审批 |
| 工作区 | 默认工作区 + 项目登记；git worktree / 共享目录 | Workflow 为全局模板；每次 Run 选择工作区 |
| 工具链 | pnpm、uv、Prettier、Ruff、pytest | 两端依赖由锁文件固定 |
| 接口类型 | OpenAPI、openapi-typescript | 从后端结构生成前端类型 |

配置中心不引入数据库、用户体系、任务队列或常驻 worker。同一数据根目录只允许一个后端实例协调写入，当前不做跨进程或跨机器同步。

## 执行与会话

- Workflow 是全局可复用模板，不绑定项目；链路是单起点有向图，就绪节点并发执行，汇合节点等待所有入边。
- 条件边只用于 JSON 产物：按点路径读取字段并与文本期望值比较；全部入边未命中的节点标记为 `skipped`。同一节点的多条出边必须使用相同产物格式。循环尚未实现。
- 运行界面登记默认工作区和项目工作区。每次 Run 显式选择工作区，并保存工作区 ID、实际执行目录和模式。
- git 项目默认创建一个 worktree，节点共享同一执行目录；非 git 项目或共享模式直接使用项目目录。
- 节点可以引用可复用 Agent 配置，也可以内联声明平台、模型、Prompt、Skill、权限模式和是否允许提问；引用在 Run 启动时展开，之后修改配置不影响该次运行。
- 模型留空时使用平台默认模型。
- 权限模式为逐次确认或全自动。逐次确认把 CLI 原生工具审批转成界面按钮；全自动直接放行，但仍受工作区边界约束。
- `ask_user` 由 CLI 原生机制产生，不注册平台工具。RuntimeRequest 持久化到 SQLite，用户回答后回传给同一个存活会话。
- 每个 NodeRun 绑定一个持久 Conversation；消息同时记录 Run、NodeRun、Attempt 和 Conversation。新 Run 默认创建新线程，启动前显式选择同一工作区和模板的历史 Run 时才复用对应线程。
- 工作区中可以选择 Agent 配置创建独立对话（`conversations.kind='chat'`）。独立对话不归属 Run，直接在工作区根目录执行，不创建 worktree；每轮使用上一轮保存的原生 `session_id` 延续，消息和待处理请求保存在 SQLite。回合执行期间不能再次发送或删除对话，结束后对话与消息保留。
- Attempt 保存 `platform` 和原生 `session_id`（Claude session / Codex thread）。Attempt 结束只表示本次 CLI 回合结束；节点默认停在待确认，由用户通过或填写反馈继续，验收后才进入下一节点。
- 应用停止时结束 CLI 进程，把未完成 Run 标记为 `interrupted`。重启后对保存了原生会话 ID 的中断 Run 自动恢复一次，其余可手动恢复；`ASOMFORGE_AUTO_RECOVER=0` 可关闭自动恢复。恢复使用最后尝试的原生会话 ID 继续，不重放旧工具副作用。并行链路中断时优先续接拓扑顺序中的第一个中断节点，其余中断节点重新执行。
- 进程死亡期间没有完成的回合不承诺精确断点，也不自动重放工具副作用。

## 配置与 Skill

- 配置中心可用类型只保留 Skill、Prompt 与运行平台，界面提供尚未实现的插件占位入口。MCP、Tool 和大模型资源已删除，不做兼容迁移。
- 平台适配器声明模型候选；认证和配置目录由 Claude Code / Codex 自己管理。平台设置只保存可执行文件路径与默认模型。
- Skill 仍作为资源保存完整包。运行时只把当前节点绑定的 Skill 写入工作区的 `.claude/skills` 或 `.agents/skills`，由 CLI 按原生机制渐进加载，不把全文拼进提示词。
- 平台检测确认程序、版本和认证状态；试运行在临时目录执行一次最小会话。检测和试运行结果分别说明范围，并关联设置版本与时间。

## 运行与恢复

- Workflow 定义保存为本地 JSON；Run 启动时固定定义快照。
- 正式产物写入 `doc/runs/<run>/artifacts` 并记录索引；过程消息与事件单独保存。
- 失败节点可以手动重试，保留旧尝试；重试使用新的执行尝试。
- 运行事件先写 SQLite 并通过 SSE 推送。自托管 Langfuse 部署保留，后续按需从适配器事件转发；观测失败不改变执行结果。
- 定时触发按固定间隔或五段 cron 在进程内轮询，到期后调用与手动运行相同的启动逻辑；`threaded` 模式复用最近一次已结束运行的节点线程。应用停止期间不执行，重启后到期触发会补跑一次。每个触发有稳定的 Webhook 令牌，`POST /api/triggers/hooks/{token}` 可立即启动一次普通 Run；当前不引入外部调度服务。
- 收件箱是运行记录的派生视图，汇总待回答、待确认和失败节点；不单独持久化待办状态，处理结果以 Run/NodeRun 状态为准。
- 节点对话线程和独立对话都只是会话的持久记录，不是跨任务的长期记忆，也不自动注入新 Run。独立对话停止后不自动重启；应用停止时未完成回合标记为中断。循环链路、运行重叠控制、A2A、长期记忆和插件接入仍未实现。

## 选择理由与边界

平台定位是流程编排与配置管理，而不是再实现一套 Agent 内核。Claude Code 与 Codex 已提供工具循环、上下文压缩、Skill 加载、权限审批和本地会话历史；AsomForge 复用这些能力，可以减少重复实现并跟随 CLI 演进。

代价是需要处理两个平台不同的会话协议和事件模型，提问、审批与恢复能力受各 CLI 版本约束。全自动模式依赖工作区隔离控制副作用。Adapter 只映射会话、事件、权限和工作区，不把外部协议扩散到领域模型。

## 后续再定

A2A 版本、外部 Agent、循环链路、运行重叠控制、运行数据版本历史、云端存储、Plugin/Capability 接入和 Langfuse 事件转发的具体范围仍待讨论。当前不引入 CrewAI、MySQL 或常驻 worker，也不为未来兼容预建多套存储实现。

决策记录见 [ADR 0005](./0005-cli-agent-control-plane.md)；旧执行链路见 [ADR 0002](./0002-v1-execution-runtime.md) 与 [ADR 0003](./0003-deep-agents-runtime.md)，均已被取代。
