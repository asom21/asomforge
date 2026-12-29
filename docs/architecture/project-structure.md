# 工程结构与模块边界

<!-- 说明前后端目录职责、依赖方向和当前实现边界。 -->

状态：配置中心与基于 Claude Code / Codex CLI 的执行已实现；组织模板、组织实例与稳定工作树、基于 handoff 的成环协作图、节点持久会话、验收与上限暂停、定时任务与 Webhook、收件箱、工作区独立对话和重启自动恢复均已落地。桌面应用（`desktop/` 模块与仓库根 `desktop/` 打包目录）提供 pywebview 窗口、系统托盘、桌面桥、单实例与开机自启，浏览器开发模式保留。Codex 用于配置检测、试运行与独立对话，组织成员固定 Claude Code。插件接入仍未实现。

## 1. 组织方式

在同一个仓库中维护 TypeScript 前端、Python 后端和设计文档。前端应用根为 `ui/`，后端应用根为 `server/`，Python 包位于 `server/src/asomforge/`；两者分别管理工具链，业务概念通过接口和产物契约衔接。

此结构服务于用户配置的 Agent 组织与协作执行。配置、画布、运行详情分别是产品能力，不意味着必须拆成多个后端服务。

产品面向个人本地运行，不建设登录、注册、多用户或租户体系。当前界面、后端和执行层都在本地，配置中心直接使用本地文件，运行记录使用 SQLite。

## 2. 模块关系

```mermaid
flowchart TB
    WEB["前端<br/>ui"] -->|接口请求与事件订阅| API["接口入口<br/>server/routes"]
    API --> CONFIG["配置中心<br/>configuration"]
    API --> EXEC["运行控制面<br/>runner"]
    API --> CHAT["独立对话<br/>runner/chat"]
    API --> WORKSPACE["工作区登记<br/>workspace"]
    API --> AGENT["Agent 配置与名片<br/>agent"]
    API --> ORG["组织模板与实例<br/>organization"]
    API --> SCHEDULE["定时任务<br/>schedule"]
    EXEC --> ORG
    EXEC --> WORKSPACE
    CHAT --> WORKSPACE
    CHAT --> AGENT
    SCHEDULE --> ORG
    SCHEDULE --> EXEC
    ORG -. "引用 Agent 与 Skill" .-> AGENT
    ORG -. "读取有效配置" .-> CONFIG
    EXEC -. "读取有效配置" .-> CONFIG
    INFRA["存储与平台设置<br/>infrastructure"] -. "实现端口" .-> CONFIG
    RUNTIME["平台适配<br/>adapters"] -. "实现端口" .-> CONFIG
    EXEC --> SESSION["Agent 会话<br/>adapters/claude、adapters/codex"]
    DESKTOP["桌面外壳<br/>desktop"] -->|"pywebview 窗口加载页面"| WEB
    DESKTOP -->|"同进程 Uvicorn 线程运行"| API
```

图中箭头表示主要源码依赖方向。`organization/` 定义组织模板、协作图和实例生命周期；`runner/` 按时间点推进节点访问与交接、处理验收和上限、维护节点持久对话与独立对话并保存 SQLite 记录；`schedule/` 负责定时任务与 Webhook；`server/routes/` 是入站适配，`infrastructure/` 和 `adapters/` 是出站适配；具体实现由 `server/src/asomforge/main.py` 组装注入。`desktop/` 是桌面外壳，承载窗口、托盘与同进程后端，不承载业务规则。执行架构见 [ADR 0005](../decisions/0005-cli-agent-control-plane.md)；Claude Code 侧改为直接驱动本机 CLI 见 [ADR 0007](../decisions/0007-local-claude-code-cli.md)；桌面交付形态见 [ADR 0008](../decisions/0008-desktop-delivery.md)。

## 3. 前端组织

`ui/src/features/` 按用户操作划分：

- `inbox/`：跨工作区收件箱，汇总待回答、待验收、上限暂停与失败事项。
- `workspaces/`：工作区侧栏、工作区首页、组织实例页、成员只读对话、独立对话与安装实例弹窗。
- `organizations/`：Agent 组织模板列表与画布编辑。
- `workflows/`：React Flow 画布、Agent 成员节点、自定义交接边与动画、节点编辑弹窗、Agent 配置管理弹窗、工作区与独立对话弹窗。
- `runs/`：运行画布、运行概览、节点详情与验收/上限/重试、提问回答、交接详情与运行时间线。
- `schedules/`：跨工作区定时任务表格、编辑弹窗与 Webhook 地址复制。
- `configuration/`：Skill、Prompt 的增删改查与导入，运行平台的检测、设置和试运行。

`app/` 组织顶层导航（收件箱、工作区、Agent 组织、定时任务、配置中心）与页面组合，`components/` 承载通用组件与确定性渐变头像，`api/` 封装后端通信，生成接口类型保存在 `api/schema.d.ts`。

`ui/src/desktop.ts` 统一封装桌面桥：检测 `window.pywebview.api` 是否存在、浏览器模式下降级为空实现，并提供产物目录拼接、收件箱通知文案与去重、应用后台判定等辅助；目录选择（`WorkspaceDialog`）、在资源管理器中打开（组织实例页 worktree 与运行详情产物区）与收件箱通知只在桌面桥可用时启用。

## 4. 后端组织

`server/` 是 Python 应用根，单一包位于 `server/src/asomforge/`；`asomforge/server/` 是入站适配层，`asomforge/main.py` 是组合根，通过 `uv run --project server python -m asomforge` 启动。以下模块路径均相对 `server/src/asomforge/`。

| 目录 | 负责 | 边界 |
| --- | --- | --- |
| `configuration/` | Skill/Prompt 资源、平台设置、导入与试运行用例和端口 | 不依赖 Web、文件系统或运行时 SDK 的具体实现 |
| `agent/` | 可复用 Agent 配置、名片自动生成、文件仓储与 Skill 引用校验 | 不保存运行状态；名片由配置推导，人不能直接编辑 |
| `organization/` | 全局组织模板、协作图校验、组织实例与模板版本快照、升级与删除守卫、稳定组织工作树 | 不保存运行状态；引用 Agent 与配置资源 ID |
| `schedule/` | 定时任务、固定间隔与 cron 到期判断、Webhook 令牌、轮询调度与运行记录 | 只启动普通 Run；实例忙碌时跳过并记录 |
| `workspace/` | 默认工作区、项目工作区登记与目录校验 | 不保存运行状态；删除登记不删除用户目录 |
| `runner/` | Run、节点访问、Handoff、Attempt、交接调度与上限、验收、自动恢复、独立对话回合与消息、Conversation、RuntimeRequest、SQLite、事件、产物、会话与实例工作树 | 不实现 Agent 循环；通过适配器启动 CLI |
| `server/routes/` | HTTP/SSE 入站适配器、请求与事件输出 | 不承载业务规则，不持有唯一状态 |
| `infrastructure/` | 文件仓储与平台设置存储 | 实现配置端口，不重新定义业务概念 |
| `adapters/` | 本机 Claude Code CLI、Codex app-server、进程与平台探测 | 把外部会话协议、事件和权限请求映射到平台契约 |
| `desktop/` | 桌面外壳：pywebview 主窗口、系统托盘、后台 Uvicorn 线程、桌面桥、单实例、开机自启、状态文件与端口选择 | 只提供本机外壳与 UI 层原生能力，业务仍走 HTTP/SSE；打包脚本与图标放仓库根 `desktop/` |

模块有多个文件时使用文件夹，文件按职责命名：

```text
configuration/
├── resources/     # contracts.py + service.py
├── platforms/     # contracts.py + service.py
├── imports/       # parsing.py + skills.py + service.py
├── errors.py
└── ports.py
adapters/
├── claude/        # detect.py + protocol.py + client.py + session.py + smoke.py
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
├── contracts.py     # AgentProfile / AgentCard / AgentProfileDraft
├── service.py       # 创建、更新、名片生成、Skill 校验与引用保护
└── repository.py    # doc/agents 文件存储
organization/        # 组织模板与实例
├── contracts.py     # Organization / AgentNode / Edge / OrganizationInstance / 草稿与校验
├── service.py       # 模板 CRUD、协作图与资源校验、实例安装/升级/删除与工作树
└── repository.py    # doc/organizations 与 doc/instances 文件存储
schedule/            # 定时任务
├── contracts.py     # ScheduledTask / ScheduledTaskDraft
├── cron.py          # 五段 cron 解析与下一次时间计算
├── service.py       # 创建、更新、到期判断与 Webhook 令牌
├── scheduler.py     # 轮询、到期启动与跳过/失败记录
└── repository.py    # doc/schedules 文件存储
workspace/           # 工作区登记
├── contracts.py     # Workspace / WorkspaceDraft
├── service.py       # 默认工作区、项目登记与删除守卫
└── repository.py    # doc/workspaces/projects 文件存储
runner/              # 运行控制面
├── contracts.py     # Run / NodeRun / Handoff / Attempt / Conversation / ChatTurn / RuntimeRequest / Artifact
├── engine.py        # 交接调度、重复访问、验收、上限、请求等待、失败与自动恢复
├── chat.py          # 独立对话的创建、回合执行、回答、取消与删除
├── store.py         # doc/runs SQLite
├── workspace.py     # 实例 git worktree / 共享目录与脏检查
├── artifacts.py     # 自由文本产物写入与读取
└── ports.py         # AgentRunner 端口
adapters/
├── claude/
│   ├── detect.py      # 定位本机安装，检测版本、认证与模型候选
│   ├── protocol.py    # 命令构建、流消息解析与控制/MCP 应答
│   ├── client.py      # ClaudeCliSession 子进程、握手、控制请求分发与清理
│   ├── session.py     # 节点与对话执行、handoff 工具注入与原生请求转发
│   └── smoke.py       # 自研客户端在临时目录执行只读试运行
└── codex/session.py   # app-server 线程、回合、提问与审批
```

### 桌面模块

```text
desktop/                 # 桌面外壳（仓库根 desktop/ 为打包脚本与图标）
├── __main__.py          # python -m asomforge.desktop 入口
├── runtime.py           # DesktopOptions、参数解析、run_desktop 启动与退出编排、图标定位
├── window.py            # DesktopWindow 显隐切换、关闭拦截、位置保存、目录选择与 UI 线程编组
├── tray.py              # ToggleGate 防抖与 pystray 托盘（显隐、开机自启、打开数据目录、退出、气泡通知）
├── backend.py           # 端口选择与持久化、监听套接字、后台 Uvicorn 线程与就绪探测
├── bridge.py            # DesktopBridge：目录选择、白名单内打开目录、通知与开机自启
├── paths.py             # 数据目录、前端产物目录与白名单根目录解析
├── singleinstance.py    # 命名互斥量单实例与已有窗口前置
├── autostart.py         # HKCU Run 项读写与自启命令生成
├── state.py             # desktop-state.json 读写与损坏回退
└── contracts.py         # 窗口尺寸常量与 DesktopState / WindowBounds 契约
```

仓库根 `desktop/` 存放打包材料：`make_icon.py` 用 Pillow 生成多尺寸 `asomforge.ico`；`asomforge.spec` 是 PyInstaller onedir 配置，打入 `ui/dist` 与图标并声明 uvicorn、pystray、pywebview 的隐藏导入；`build_desktop.py` 先执行 `pnpm --dir ui build` 再调用 PyInstaller，输出 `dist/desktop/AsomForge/AsomForge.exe`；`rthook_stdio.py` 在无控制台模式下把为空的 `sys.stdout`/`sys.stderr` 接到空设备。构建产物 `dist/`、`build/` 不提交。

`engine.py` 是当前最大的单文件（约 1200 行），围绕任务状态机和节点执行展开；后续如需拆分应保持契约与行为边界，不按函数机械拆散。

执行链路保留：单起点且允许成环的协作图、handoff 工具交接、验收后生效、节点持久会话与多次访问、边与激活上限暂停、活动任务互斥、实例工作树、全自动与逐次确认、提问与权限审批、手动重试、原生会话恢复、重启自动恢复、独立对话、定时任务与 Webhook、SQLite 运行记录和 SSE。

## 5. 状态与数据边界

- 组织模板可被安装为多个工作区的组织实例；每个实例固定模板版本快照与稳定组织工作树。运行任务时使用实例快照，后续模板修改不影响已启动任务，升级需显式进行且实例空闲。
- 每次 Run 固定定义快照、名片快照、解析成员配置、工作区与工作树路径、输入及上限额度；节点访问记录成员、访问序号、状态、验收与上限暂停信息；Attempt 记录平台、原生会话与尝试结果。Run 记录是否已自动恢复，同一中断只自动尝试一次。
- 同一实例中同一成员的访问共享一个持久 Conversation 与原生会话；界面只读查看。不同任务之间不自动注入历史产物；新任务从根节点开始，按输入执行。
- 交接状态为 proposed、pending、consumed 或 canceled；同一来源访问对同一目标只保留一条 proposed 建议，本轮结束前可被覆盖；验收通过后转为 pending，被调度创建下游访问后为 consumed。
- 独立对话使用同一 Conversation 记录（`kind=chat`），但不归属 Run，也不使用实例工作树；回合、消息和请求单独保存在 SQLite。每轮沿用上一轮的原生 CLI 会话 ID，不产生正式产物。
- 收件箱从运行记录派生，汇总请求、待验收、上限暂停和失败事项；不单独保存待办状态。
- 正式产物、过程消息与执行日志分别管理；正式产物为自由文本 Markdown。
- 前端展示状态，持久化记录支撑执行推进和恢复；底层会话通过适配器关联，不取代平台运行记录。
- 配置中心使用 doc/config/ 下的本地文件，private/ 与 logs/ 分别保存私密数据与日志，遵循[本地目录约定](../../doc/README.md)。

具体对象定义参见 [领域术语](../../GLOSSARY.md) 与 [架构与核心概念](../../AsomForge-项目说明与架构设计.md)。

## 6. 当前交付范围

配置中心前后端、文件仓储、Skill/Prompt 导入、Claude Code / Codex 检测试运行、工作区登记、组织模板与实例、handoff 协作执行、节点持久会话、验收与上限、定时任务与 Webhook、收件箱、独立对话、重启自动恢复与桌面应用入口（窗口、托盘、桌面桥、单实例、开机自启与 PyInstaller onedir 打包）已落地；相关入口和命令见 README。

执行层已切换为 Claude Code / Codex CLI 控制平面：组织成员使用 `adapters/claude/session.py` 注入的进程内 MCP handoff 工具；独立对话可使用 Claude Code 或 Codex。MCP、Tool、全局大模型和 DeepSeek Harness 已删除。插件接入尚未实现，当前目录不表示这些能力已经可用。

已经提供前后端依赖锁文件、OpenAPI 和生成接口类型；SQLite 运行记录结构与当前模型对齐，定时任务使用进程内轮询。数据库迁移和部署脚本尚未引入。
