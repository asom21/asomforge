# 技术路线

<!-- 记录已采用的技术方案、选择理由及后续待定事项。 -->

## 当前落地

AsomForge 采用 TypeScript 前端、Python 后端和本地文件，是个人本机运行的控制平面。后端按 `configuration/`、`workflow/`、`runner/`、`adapters/` 分模块，`server/routes/` 只负责 HTTP/SSE，`infrastructure/` 实现文件与平台设置存储，`main.py` 负责组装注入。

Agent 执行不在 AsomForge 内实现。Claude Code 通过 Claude Agent SDK 连接，Codex 通过 `codex app-server` 的 stdio JSON-RPC 连接；平台只负责启动会话、转发消息、保存运行时请求、接收回答和维护运行记录。

| 部分 | 已采用 | 说明 |
| --- | --- | --- |
| 界面 | React、TypeScript、Vite、React Flow | 画布、节点编辑、运行详情与配置表格 |
| 后端 | Python 3.12+、FastAPI、Pydantic | 边界结构校验与 HTTP/SSE 接口 |
| 配置存储 | JSON、Skill 目录 | Skill、Prompt 与平台设置保存在 doc/ 下 |
| 运行记录 | SQLite | `doc/runs/runs.sqlite3`；Run、NodeRun、Attempt、消息、请求、产物索引和事件 |
| 执行 | Claude Agent SDK、Codex app-server | 长连接会话、原生提问与权限审批 |
| 工作区 | git worktree / 共享目录 | 每个 Workflow 绑定项目；默认每次 Run 独立 worktree |
| 工具链 | pnpm、uv、Prettier、Ruff、pytest | 两端依赖由锁文件固定 |
| 接口类型 | OpenAPI、openapi-typescript | 从后端结构生成前端类型 |

配置中心不引入数据库、用户体系、任务队列或常驻 worker。同一数据根目录只允许一个后端实例协调写入，当前不做跨进程或跨机器同步。

## 执行与会话

- 一个 Workflow 绑定一个本地项目工作区；节点按线性顺序执行。
- 每次 Run 创建一个 git worktree，节点共享同一工作区；非 git 项目退回共享目录。
- 节点声明平台、模型、权限模式和是否允许提问。模型留空时使用平台默认模型。
- 权限模式为逐次确认或全自动。逐次确认把 CLI 原生工具审批转成界面按钮；全自动直接放行，但仍受工作区边界约束。
- `ask_user` 由 CLI 原生机制产生，不注册平台工具。RuntimeRequest 持久化到 SQLite，用户回答后回传给同一个存活会话。
- Attempt 保存 `platform` 和原生 `session_id`（Claude session / Codex thread）。
- 应用停止时结束 CLI 进程，把未完成 Run 标记为 `interrupted`。重启后由用户点击恢复，使用最后尝试的原生会话 ID 继续，不自动运行。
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
- 第一版不做条件分支、循环、并行汇合、定时调度、自动崩溃恢复、A2A 和长期记忆。

## 选择理由与边界

平台定位是流程编排与配置管理，而不是再实现一套 Agent 内核。Claude Code 与 Codex 已提供工具循环、上下文压缩、Skill 加载、权限审批和本地会话历史；AsomForge 复用这些能力，可以减少重复实现并跟随 CLI 演进。

代价是需要处理两个平台不同的会话协议和事件模型，提问、审批与恢复能力受各 CLI 版本约束。全自动模式依赖工作区隔离控制副作用。Adapter 只映射会话、事件、权限和工作区，不把外部协议扩散到领域模型。

## 后续再定

A2A 版本、外部 Agent、条件分支与并行汇合、定时调度、自动恢复、运行数据版本历史、云端存储、Plugin/Capability 接入和 Langfuse 事件转发的具体范围仍待讨论。当前不引入 CrewAI、MySQL 或常驻 worker，也不为未来兼容预建多套存储实现。

决策记录见 [ADR 0005](./0005-cli-agent-control-plane.md)；旧执行链路见 [ADR 0002](./0002-v1-execution-runtime.md) 与 [ADR 0003](./0003-deep-agents-runtime.md)，均已被取代。
