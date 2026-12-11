# 工程结构与模块边界

<!-- 说明前后端目录职责、依赖方向和当前实现边界。 -->

状态：配置中心与基于 Claude Code / Codex CLI 的执行已实现；链路支持并行分支、汇合和条件边，支持固定间隔/cron 定时触发、Webhook 入口、工作区独立对话和重启自动恢复。循环链路和插件接入仍未实现。

## 1. 组织方式

在同一个仓库中维护 TypeScript 前端、Python 后端和设计文档。前端应用根为 `ui/`，后端应用根为 `server/`，Python 包位于 `server/src/asomforge/`；两者分别管理工具链，业务概念通过接口和产物契约衔接。

此结构服务于用户配置的 Agent 协作链路。配置、画布、运行详情分别是产品能力，不意味着必须拆成三个后端服务。

产品面向个人本地运行，配置中心与运行界面是两大入口，不建设登录、注册、多用户或租户体系。当前界面、后端和执行层都在本地，配置中心直接使用本地文件；配置中心使用一个本地后端进程；后续执行进程组织另行设计。

## 2. 模块关系

```mermaid
flowchart TB
    WEB["前端<br/>ui"] -->|接口请求与事件订阅| API["接口入口<br/>server/routes"]
    API --> CONFIG["配置中心<br/>configuration"]
    API --> EXEC["运行控制面<br/>runner"]
    API --> CHAT["独立对话<br/>runner/chat"]
    API --> WORKSPACE["工作区登记<br/>workspace"]
    API --> AGENT["Agent 配置<br/>agent"]
    API --> TRIGGER["定时触发<br/>trigger"]
    EXEC --> WORKFLOW["全局模板<br/>workflow"]
    EXEC --> WORKSPACE
    CHAT --> WORKSPACE
    TRIGGER --> EXEC
    WORKFLOW -. "引用 Agent" .-> AGENT
    EXEC -. "读取有效配置" .-> CONFIG
    INFRA["存储与平台设置<br/>infrastructure"] -. "实现端口" .-> CONFIG
    RUNTIME["平台适配<br/>adapters"] -. "实现端口" .-> CONFIG
    EXEC --> SESSION["Agent 会话<br/>adapters/claude、adapters/codex"]
```

图中箭头表示主要源码依赖方向。`configuration/` 和 `workflow/` 定义资源与画布；`runner/` 按有向图并发推进运行、维护独立对话、准备工作区并保存 SQLite 记录；`server/routes/` 是入站适配，`infrastructure/` 和 `adapters/` 是出站适配；具体实现由 `server/src/asomforge/main.py` 组装注入。执行架构见 [ADR 0005](../decisions/0005-cli-agent-control-plane.md)。

## 3. 前端组织

`ui/src/features/` 按用户操作划分：

- `configuration/`：Skill、Prompt 的增删改查与导入，运行平台的检测、设置和试运行。
- `workflows/`：项目工作区入口、全局流程模板、Agent 配置管理、独立对话、画布、节点、并行/条件连线与协作链路定义。
- `runs/`：只读运行画布、提问/授权弹窗、恢复入口、节点详情、产物与历史。

`app/` 组织页面，`components/` 承载通用组件，`api/` 封装后端通信，生成接口类型保存在 api/schema.d.ts，types/ 仍预留。

## 4. 后端组织

`server/` 是 Python 应用根，单一包位于 `server/src/asomforge/`；`asomforge/server/` 是入站适配层，`asomforge/main.py` 是组合根，通过 `uv run --project server python -m asomforge` 启动。以下模块路径均相对 `server/src/asomforge/`。

| 目录 | 负责 | 边界 |
| --- | --- | --- |
| `configuration/` | Skill/Prompt 资源、平台设置、导入与试运行用例和端口 | 不依赖 Web、文件系统或运行时 SDK 的具体实现 |
| `agent/` | 可复用 Agent 配置、文件仓储与 Skill 引用校验 | 不保存运行状态；被节点引用时拒绝删除 |
| `trigger/` | 项目定时触发、固定间隔与 cron 到期判断、Webhook 入口、轮询调度与触发记录 | 只启动普通 Run；不引入外部调度服务 |
| `workspace/` | 默认工作区、项目工作区登记、目录校验与 Run 执行目录解析 | 不保存运行状态；删除登记不删除用户目录 |
| `workflow/` | 全局 Workflow 模板、文件仓储和单起点有向图校验 | 不绑定项目、不保存运行状态；引用 Agent 与配置资源 ID |
| `runner/` | Run/NodeRun/Attempt、并行与条件调度、自动恢复、独立对话的回合与消息、Conversation、RuntimeRequest、SQLite、事件、产物、会话与执行目录 | 不实现 Agent 循环；通过适配器启动 CLI |
| `server/routes/` | HTTP/SSE 入站适配器、请求与事件输出 | 不承载业务规则，不持有唯一状态 |
| `infrastructure/` | 文件仓储与平台设置存储 | 实现配置端口，不重新定义业务概念 |
| `adapters/` | Claude Agent SDK、Codex app-server、进程与平台探测 | 把外部会话协议、事件和权限请求映射到平台契约 |

模块有多个文件时使用文件夹，文件按职责命名：

```text
configuration/
├── resources/     # contracts.py + service.py
├── platforms/     # contracts.py + service.py
├── imports/       # parsing.py + skills.py + service.py
├── errors.py
└── ports.py
adapters/
├── claude/        # detect.py + smoke.py + session.py
├── codex/         # detect.py + smoke.py + session.py + transport.py
├── processes.py
├── prompts.py
├── skills.py
└── platform_probe.py
```

`contracts.py` 放类型与校验，`service.py` 放用例；适配器按生命周期拆分。单文件模块不强行建目录；单个文件约 180 行以内且职责单一时不再拆分。

### 执行模块

```text
agent/               # 可复用 Agent 配置
├── contracts.py     # AgentProfile / AgentProfileDraft
├── service.py       # 创建、更新、Skill 校验与引用保护
└── repository.py    # doc/agents 文件存储
trigger/             # 项目定时触发
├── contracts.py     # Trigger / TriggerDraft
├── cron.py          # 五段 cron 解析与下一次时间计算
├── service.py       # 创建、更新、到期判断与 Webhook 令牌
├── scheduler.py     # 轮询、共用启动逻辑与触发调用
└── repository.py    # doc/triggers 文件存储
workspace/           # 工作区登记
├── contracts.py     # Workspace / WorkspaceDraft
├── service.py       # 默认工作区、项目登记与目录解析
└── repository.py    # doc/workspaces/projects 文件存储
workflow/            # 全局模板定义
├── contracts.py     # Workflow / Node / Edge / EdgeCondition
├── service.py       # 保存、校验、revision
└── repository.py    # doc/workflows 文件存储
runner/              # 运行控制面
├── contracts.py     # Run / NodeRun / Attempt / Conversation / ChatTurn / RuntimeRequest / Artifact / Event
├── engine.py        # 有向图并发调度、条件边、汇合、请求等待、回答与自动恢复
├── chat.py          # 独立对话的创建、回合执行、回答、取消与删除
├── store.py         # doc/runs SQLite
├── workspace.py     # git worktree / 共享目录
├── artifacts.py     # 产物写入与契约校验
└── ports.py         # AgentRunner 端口
adapters/
├── claude/session.py  # Claude Agent SDK 会话与 canUseTool
└── codex/session.py   # app-server 线程、回合、提问与审批
```

执行链路保留：单起点有向图、并行分支与汇合、按 JSON 字段激活的条件边、手动运行、固定间隔与 cron 定时触发、本机 Webhook 入口、工作区独立对话、CLI 原生提问与权限审批、手动重试、原生会话恢复、重启自动恢复、SQLite 运行记录和 SSE。独立对话直接在工作区目录执行，不创建 worktree；界面在运行回合期间轮询刷新。循环链路和插件接入仍未实现，见 [ADR 0005](../decisions/0005-cli-agent-control-plane.md)。

已有逻辑架构中的交接、人工交互和恢复等职责，后续按产品上下文新增模块，沿用同一文件夹与契约/行为分离模式，当前不为这些职责生成空类或额外包。

## 5. 状态与数据边界

- Workflow 模板可被多个工作区复用；每次执行创建独立 Run。模板必须只有一个起点且无环；同一节点的多条出边并行执行，条件边按源节点 JSON 产物字段判断是否激活，未激活分支标记为 `skipped`。
- Run 固定所用定义版本、解析后的 Agent 配置、工作区 ID、实际执行目录和 CLI 会话；NodeRun 和 Attempt 记录节点状态及尝试。Run 记录是否已自动恢复，同一中断只自动尝试一次。
- NodeRun 绑定持久 Conversation；消息保留所属 Run 和 Attempt。新 Run 默认新建线程，显式选择历史 Run 时复用对应节点线程。
- 独立对话使用同一 Conversation 记录（`kind=chat`），但不归属 Run；回合、消息和请求单独保存在 SQLite。每轮沿用上一轮的原生 CLI 会话 ID，消息记录会话输入输出，不产生正式产物。
- 收件箱从运行记录派生，不单独保存待办状态；处理完成以 Run/NodeRun 状态变化为准。
- 正式产物、过程消息与执行日志分别管理。
- 前端展示状态，持久化记录支撑执行推进和恢复。
- 底层会话通过适配器关联，不取代平台运行记录。
- 配置中心使用 doc/config/ 下的本地文件，private/ 与 logs/ 分别保存私密数据与日志，遵循[本地目录约定](../../doc/README.md)。现有 docs/ 目录继续保存项目文档。
- 配置中心不引入数据库；执行链路使用 `doc/runs/runs.sqlite3` 保存运行记录，产物正文仍落在文件。

具体对象定义参见 [架构与核心概念](../../AsomForge-项目说明与架构设计.md)。

## 6. 当前交付范围

配置中心前后端、文件仓储、Skill/Prompt 导入、Claude Code / Codex 检测试运行、工作区登记、并行/条件 CLI 执行、定时与 Webhook 触发、重启自动恢复和工作区独立对话已落地；相关入口和命令见 README。

执行层已切换为 Claude Code / Codex CLI 控制平面：`adapters/claude/session.py`、`adapters/codex/session.py`、工作区、运行时请求和原生会话恢复均已实现。MCP、Tool、全局大模型和 DeepSeek Harness 已删除。循环链路和 Plugin 接入尚未实现，当前目录不表示这些能力已经可用。

已经提供前后端依赖锁文件、OpenAPI 和生成接口类型；SQLite 运行记录已引入，定时触发使用进程内轮询。数据库迁移和部署脚本尚未引入。
