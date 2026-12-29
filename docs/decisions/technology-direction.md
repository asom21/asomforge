# 技术路线

<!-- 记录已采用的技术方案、选择理由及后续待定事项。 -->

## 当前落地

AsomForge 采用 TypeScript 前端、Python 后端和本地文件，是个人本机运行的控制平面。后端按 `configuration/`、`agent/`、`organization/`、`workspace/`、`schedule/`、`runner/`、`adapters/` 分模块，`server/routes/` 只负责 HTTP/SSE，`infrastructure/` 实现文件与平台设置存储，`main.py` 负责组装注入。

Agent 执行不在 AsomForge 内实现。Claude Code 直接驱动本机安装的 Claude Code CLI（stream-json 控制协议），Codex 通过 `codex app-server` 的 stdio JSON-RPC 连接；平台只负责启动会话、注入协作工具、转发消息、保存运行时请求、接收回答和维护运行记录。

| 部分 | 已采用 | 说明 |
| --- | --- | --- |
| 界面 | React、TypeScript、Vite、React Flow | 顶层入口导航、画布、节点/边动画、运行详情与配置表格 |
| 后端 | Python 3.12+、FastAPI、Pydantic | 边界结构校验与 HTTP/SSE 接口 |
| 配置存储 | JSON、Skill 目录 | Skill、Prompt 与平台设置保存在 doc/ 下 |
| 运行记录 | SQLite | `doc/runs/runs.sqlite3`；Run、节点访问、Handoff、Attempt、对话线程、独立对话回合、消息、请求、产物索引和事件 |
| Agent 配置 | JSON | `doc/agents/<id>.json`；保存时自动生成 Agent 名片 |
| 组织模板 | JSON | `doc/organizations/<id>.json`；全局模板，带 revision |
| 组织实例 | JSON + git worktree | `doc/instances/<id>.json`；固定模板版本快照，拥有稳定工作树 |
| 定时任务 | JSON + 进程内轮询 | `doc/schedules/<id>.json`；固定间隔或五段 cron 启动普通 Run，并提供本机 Webhook 入口，不引入外部调度服务 |
| 执行 | 本机 Claude Code CLI、Codex app-server | 长连接会话、原生提问与权限审批；组织成员固定 Claude Code |
| 协作交接 | 进程内 MCP 工具 `handoff` | 交给 Claude Code CLI，由自研客户端按 JSON-RPC 应答 `mcp_message`；`mcp__asomforge__handoff` 校验目标并写入建议交接 |
| 工作区 | 默认工作区位于用户文档目录 + 项目登记；实例级 worktree / 共享目录 | 默认目录可由启动配置覆盖；组织模板为全局模板；组织实例安装在工作区中 |
| 工具链 | pnpm、uv、Prettier、Ruff、pytest | 两端依赖由锁文件固定 |
| 接口类型 | OpenAPI、openapi-typescript | 从后端结构生成前端类型 |
| 桌面端 | pywebview 6.x（EdgeChromium/WebView2）+ PyInstaller onedir + pystray | 单进程：主线程窗口 + 后台 Uvicorn 线程；系统托盘常驻，关闭窗口隐藏、托盘“退出”才停止；默认数据根目录用户文档目录下 `AsomForge/data` 与状态文件 `desktop-state.json`；端口优先 17801 并持久化；单实例命名互斥量与窗口前置；开机自启写 HKCU Run 值 `AsomForge`；依赖归入可选组 `desktop`，打包与依赖都不含 Claude Code / Codex CLI，浏览器开发模式保留 |

配置中心不引入数据库、用户体系、任务队列或常驻 worker。同一数据根目录只允许一个后端实例协调写入，当前不做跨进程或跨机器同步。

## 执行与会话

- 组织模板是全局可复用定义，不绑定项目；协作图要求单起点、全部可达、无自环、同一有序对只有一条边，允许成环，没有条件边、产物契约或跳过状态。写操作带 revision 冲突检查。
- Agent 配置保存平台、模型、Prompt、Skill、权限模式和是否允许提问；创建和更新时自动生成名片（角色、简介、能力、需要输入、产出、交接提示）。能力来自绑定 Skill 名称与描述，需要输入与产出从 Prompt 常见前缀提取并带默认回退；人不能直接编辑名片，也不手写交接格式。
- 组织成员引用 Agent 配置或内联声明配置，固定启用 Claude Code；任务启动时把引用展开为固定快照，之后修改不影响已启动任务。模型留空时使用平台默认模型。
- 权限模式为逐次确认或全自动。逐次确认把 CLI 原生工具审批转成界面按钮；全自动直接放行，但仍受工作区边界约束。`handoff` 工具调用不触发工具审批。
- 组织实例安装在工作区中，保存组织模板版本快照；模板更新后由用户显式升级，实例忙碌时禁止升级和删除。git 项目为实例创建稳定 worktree 与分支；非 git 项目退回共享目录，同一非 git 工作区只允许一个实例。
- 每个任务在所属实例的工作树中执行；同一实例同一时刻只允许一个活动任务。成员的所有访问和任务共享该实例中该成员的持久 Conversation 与原生会话，界面只读查看。不同任务之间不自动注入历史产物。
- 节点通过 `handoff(target, summary, inputs)` 提出交接：一次一个直接下游，一轮可多次调用，同一目标后一次覆盖前一次，非法目标返回工具错误；有出边的节点本轮未提交任何交接时自动纠正最多 2 次，仍缺失则失败。交接建议在本轮结束且验收通过后才生效，上游正式产物自动附带；下游输入由发送方名片、摘要、输入和产物正文组成。
- 同一成员在任务中可被多次激活，每次生成不可变访问记录；调度器消费 pending 交接创建下游访问，目标节点已有活动访问时保持等待。失败会结束整个任务，取消其他活动访问、未处理请求与未生效交接；重试保留旧尝试。
- 接线默认上限为每条有向边 3 次交接、每次任务 50 次激活；超过时节点访问停在待确认并带违规说明，运行进入上限暂停状态并出现在收件箱，用户确认后按差额增加额度继续。
- 验收通过后交接变为待消费；填写修改意见会丢弃本轮交接建议并在同一会话中带反馈重跑（新尝试）；失败节点可重试。
- Attempt 保存 `platform` 和原生 `session_id`。节点默认在完成后停在待确认，CLI 回合结束本身不会自动推进节点。
- 应用停止时结束 CLI 进程，把未完成任务标记为 `interrupted`。重启后对保存了原生会话 ID 的中断任务自动恢复一次，其余可手动恢复；`ASOMFORGE_AUTO_RECOVER=0` 可关闭自动恢复。恢复失败或无法恢复时自动开启新会话并显示系统提示，不重放旧工具副作用。
- 工作区中可以选择 Agent 配置创建独立对话（`conversations.kind='chat'`）。独立对话不归属任务，直接在工作区根目录执行，不创建 worktree；每轮使用上一轮保存的原生 `session_id` 延续，消息和待处理请求保存在 SQLite。Codex 仅在此处与配置检测/试运行中使用。
- 进程死亡期间没有完成的回合不承诺精确断点，也不自动重放工具副作用。

## 配置与 Skill

- 配置中心可用类型只保留 Skill、Prompt 与运行平台，界面提供尚未实现的插件占位入口。MCP、Tool 和大模型资源已删除，不做兼容迁移。
- 平台适配器声明模型候选；认证和配置目录由 Claude Code / Codex 自己管理。平台设置只保存可执行文件路径与默认模型。
- Skill 仍作为资源保存完整包。运行时只把当前节点绑定的 Skill 写入工作区的 `.claude/skills` 或 `.agents/skills`，由 CLI 按原生机制渐进加载，不把全文拼进提示词。
- 平台检测确认程序、版本和认证状态；试运行在临时目录执行一次最小会话。检测和试运行结果分别说明范围，并关联设置版本与时间。

## 运行与恢复

- 组织模板、组织实例、Agent 配置与定时任务保存为本地 JSON；任务启动时固定组织模板、名片与成员配置快照。
- 正式产物写入 `doc/runs/<run>/artifacts`（自由文本 Markdown）并记录索引；过程消息与事件单独保存。
- 运行事件先写 SQLite 并通过 SSE 推送。自托管 Langfuse 部署保留，后续按需从适配器事件转发；观测失败不改变执行结果。
- 定时任务按固定间隔或五段 cron 在进程内轮询，到期后调用与手动运行相同的启动逻辑；实例忙碌时跳过并记录，应用停止期间不执行，重启后到期触发补跑一次。每个定时任务有稳定的 Webhook 令牌，`POST /api/schedules/hooks/{token}` 可立即启动一次普通 Run，实例忙碌或任务停用时返回冲突。
- 收件箱是运行记录的派生视图，汇总待回答、待验收、上限暂停和失败节点；不单独持久化待办状态，处理结果以 Run/节点访问状态为准。
- 节点对话线程与独立对话都只是会话的持久记录，不是跨任务的长期记忆，也不自动注入新任务。独立对话停止后不自动重启；应用停止时未完成回合标记为中断。插件接入、自主分派、动态创建节点与长期记忆仍未实现。
- 桌面应用只是外壳，不改变上述运行语义：关闭窗口隐藏到托盘继续运行，托盘“退出”才停止后端并触发中断与自动恢复；桌面默认数据根目录为用户文档目录下 `AsomForge/data`，开发模式默认仍为仓库 `doc/`。系统通知经 pystray 托盘气泡发送（Windows 10+ 显示为系统通知），气泡点击不回调应用。

## 选择理由与边界

平台定位是组织协作与配置管理，而不是再实现一套 Agent 内核。Claude Code 与 Codex 已提供工具循环、上下文压缩、Skill 加载、权限审批和本地会话历史；AsomForge 复用这些能力，可以减少重复实现并跟随 CLI 演进。通过 Claude Code CLI 的 stream-json 控制协议注入 MCP 工具，让 Agent 在原生回合内表达交接意图，而不在平台内解析输出协议或实现条件路由。

代价是需要处理两个平台不同的会话协议和事件模型，提问、审批与恢复能力受各 CLI 版本约束。全自动模式依赖实例工作树隔离控制副作用。Adapter 只映射会话、事件、权限和工作区，不把外部协议扩散到领域模型。

## 后续再定

外部 Agent 与 A2A、插件/Capability 接入、运行数据版本历史、云端存储、Langfuse 事件转发、多后端实例协调和更细的并发策略仍待讨论。当前不引入 CrewAI、MySQL 或常驻 worker，也不为未来兼容预建多套存储实现。

决策记录见 [ADR 0005](./0005-cli-agent-control-plane.md)；Claude Code 侧改为直接驱动本机 CLI 见 [ADR 0007](./0007-local-claude-code-cli.md)；桌面端交付形态见 [ADR 0008](./0008-desktop-delivery.md)；旧执行链路见 [ADR 0002](./0002-v1-execution-runtime.md) 与 [ADR 0003](./0003-deep-agents-runtime.md)，均已被取代。
