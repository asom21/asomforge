# 工程结构与模块边界

<!-- 说明前后端目录职责、依赖方向和当前实现边界。 -->

状态：配置中心与基于 Claude Code / Codex CLI 的线性执行已实现；条件/并行链路、调度和自动恢复仍未实现。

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
    EXEC --> WORKFLOW["画布定义<br/>workflow"]
    EXEC -. "读取有效配置" .-> CONFIG
    INFRA["存储与平台设置<br/>infrastructure"] -. "实现端口" .-> CONFIG
    RUNTIME["平台适配<br/>adapters"] -. "实现端口" .-> CONFIG
    EXEC --> SESSION["Agent 会话<br/>adapters/claude、adapters/codex"]
```

图中箭头表示主要源码依赖方向。`configuration/` 和 `workflow/` 定义资源与画布；`runner/` 推进运行、准备工作区并保存 SQLite 记录；`server/routes/` 是入站适配，`infrastructure/` 和 `adapters/` 是出站适配；具体实现由 `server/src/asomforge/main.py` 组装注入。执行架构见 [ADR 0005](../decisions/0005-cli-agent-control-plane.md)。

## 3. 前端组织

`ui/src/features/` 按用户操作划分：

- `configuration/`：Skill、Prompt 的增删改查与导入，运行平台的检测、设置和试运行。
- `workflows/`：画布、节点和协作链路定义，包含项目工作区与节点权限模式。
- `runs/`：只读运行画布、提问/授权弹窗、恢复入口、节点详情、产物与历史。

`app/` 组织页面，`components/` 承载通用组件，`api/` 封装后端通信，生成接口类型保存在 api/schema.d.ts，types/ 仍预留。

## 4. 后端组织

`server/` 是 Python 应用根，单一包位于 `server/src/asomforge/`；`asomforge/server/` 是入站适配层，`asomforge/main.py` 是组合根，通过 `uv run --project server python -m asomforge` 启动。以下模块路径均相对 `server/src/asomforge/`。

| 目录 | 负责 | 边界 |
| --- | --- | --- |
| `configuration/` | Skill/Prompt 资源、平台设置、导入与试运行用例和端口 | 不依赖 Web、文件系统或运行时 SDK 的具体实现 |
| `workflow/` | Workflow 定义、文件仓储和线性图校验 | 不保存运行状态；引用配置资源 ID |
| `runner/` | Run/NodeRun/Attempt、RuntimeRequest、SQLite、事件、产物、会话与工作区 | 不实现 Agent 循环；通过适配器启动 CLI |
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
workflow/            # 画布定义
├── contracts.py     # Workflow / Node / Edge
├── service.py       # 保存、校验、revision
└── repository.py    # doc/workflows 文件存储
runner/              # 运行控制面
├── contracts.py     # Run / NodeRun / Attempt / RuntimeRequest / Artifact / Event
├── engine.py        # 线性调度、请求等待、回答与恢复
├── store.py         # doc/runs SQLite
├── workspace.py     # git worktree / 共享目录
├── artifacts.py     # 产物写入与契约校验
└── ports.py         # AgentRunner 端口
adapters/
├── claude/session.py  # Claude Agent SDK 会话与 canUseTool
└── codex/session.py   # app-server 线程、回合、提问与审批
```

执行链路保留：线性链路、手动运行、CLI 原生提问与权限审批、手动重试、原生会话恢复、SQLite 运行记录和 SSE。条件/并行、调度和自动恢复仍未实现，见 [ADR 0005](../decisions/0005-cli-agent-control-plane.md)。

已有逻辑架构中的交接、人工交互和恢复等职责，后续按产品上下文新增模块，沿用同一文件夹与契约/行为分离模式，当前不为这些职责生成空类或额外包。

## 5. 状态与数据边界

- 链路定义可复用；每次执行创建独立 Run。
- Run 固定所用定义版本；NodeRun 和 Attempt 记录节点状态及尝试。
- 正式产物、过程消息与执行日志分别管理。
- 前端展示状态，持久化记录支撑执行推进和恢复。
- 底层会话通过适配器关联，不取代平台运行记录。
- 配置中心使用 doc/config/ 下的本地文件，private/ 与 logs/ 分别保存私密数据与日志，遵循[本地目录约定](../../doc/README.md)。现有 docs/ 目录继续保存项目文档。
- 配置中心不引入数据库；执行链路使用 `doc/runs/runs.sqlite3` 保存运行记录，产物正文仍落在文件。

具体对象定义参见 [架构与核心概念](../../AsomForge-项目说明与架构设计.md)。

## 6. 当前交付范围

配置中心前后端、文件仓储、Skill/Prompt 导入、Claude Code / Codex 检测试运行和线性 CLI 执行已落地；相关入口和命令见 README。

执行层已切换为 Claude Code / Codex CLI 控制平面：`adapters/claude/session.py`、`adapters/codex/session.py`、工作区、运行时请求和原生会话恢复均已实现。MCP、Tool、全局大模型和 DeepSeek Harness 已删除。条件/并行、定时调度、自动恢复和 Plugin 接入尚未实现，当前目录不表示这些能力已经可用。

已经提供前后端依赖锁文件、OpenAPI 和生成接口类型；SQLite 运行记录已引入。定时调度、数据库迁移和部署脚本尚未引入。
