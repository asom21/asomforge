# 工程结构与模块边界

<!-- 说明前后端目录职责、依赖方向和当前实现边界。 -->

状态：配置中心与第一版线性 Agent 执行已实现；条件/并行链路、调度和自动恢复仍未实现。

## 1. 组织方式

在同一个仓库中维护 TypeScript 前端、Python 后端和设计文档。前后端分别管理工具链；业务概念通过接口和产物契约衔接。

此结构服务于用户配置的 Agent 协作链路。配置、画布、运行详情分别是产品能力，不意味着必须拆成三个后端服务。

产品面向个人本地运行，配置中心与运行界面是两大入口，不建设登录、注册、多用户或租户体系。当前界面、后端和执行层都在本地，配置中心直接使用本地文件；配置中心使用一个本地后端进程；后续执行进程组织另行设计。

## 2. 模块关系

```mermaid
flowchart TB
    WEB["前端<br/>frontend"] -->|接口请求与事件订阅| API["接口入口<br/>api"]
    API --> CONFIG["配置中心<br/>configuration"]
    API --> EXEC["运行执行<br/>execution"]
    EXEC --> WORKFLOW["画布定义<br/>workflow"]
    EXEC -. "读取有效配置" .-> CONFIG
    INFRA["存储与平台设置<br/>infrastructure"] -. "实现端口" .-> CONFIG
    RUNTIME["运行时适配<br/>runtimes"] -. "实现端口" .-> CONFIG
    AGENT["节点 Agent 运行时<br/>runtimes/agent"] -. "实现" .-> EXEC
    WORKER["执行入口<br/>worker（预留）"] -. "后续接入" .-> EXEC
```

图中箭头表示主要源码依赖方向。`configuration/` 和 `workflow/` 定义资源与画布；`execution/` 推进运行并保存 SQLite 记录；`api/` 是入站适配，`infrastructure/` 和 `runtimes/` 是出站适配；具体实现由 main.py 组装注入。

## 3. 前端组织

`frontend/src/features/` 按用户操作划分：

- `configuration/`：Skill、MCP、Prompt、大模型、运行平台配置的管理、导入及适用的校验与可用性测试；Tool 导航预留，暂不实现。
- `workflows/`：画布、节点和协作链路定义。
- `runs/`：只读运行画布、提问与节点详情弹窗、产物与历史。

`app/` 组织页面，`components/` 承载通用组件，`api/` 封装后端通信，生成接口类型保存在 api/schema.d.ts，types/ 仍预留。

## 4. 后端组织

| 目录 | 负责 | 边界 |
| --- | --- | --- |
| `configuration/` | 配置资源类型、校验、保存/导入/检查用例与端口 | 不依赖 Web、文件系统或运行时 SDK 的具体实现 |
| `workflow/` | Workflow 定义、文件仓储和线性图校验 | 不保存运行状态；引用配置资源 ID |
| `execution/` | Run/NodeRun/Attempt、SQLite 运行记录、事件和产物 | 不直接实现模型或 MCP 细节 |
| `api/` | HTTP/SSE 入站适配器、请求与事件输出 | 不承载业务规则，不持有唯一状态 |
| `infrastructure/` | 文件仓储与平台设置存储 | 实现配置端口，不重新定义业务概念 |
| `runtimes/` | MCP、模型 HTTP、Codex、Harness 和 Deep Agents Agent 适配器 | 将外部协议、进程、会话与模型循环映射到统一结果 |
| `worker/` | 后台执行入口和生命周期协调 | 预留，后续执行阶段实现 |

模块有多个文件时使用文件夹，文件按职责命名：

```text
configuration/
├── resources/     # contracts.py + service.py
├── checks/        # contracts.py + service.py
├── models/        # contracts.py + service.py
├── platforms/     # contracts.py + service.py
├── imports/       # parsing.py + skills.py + service.py
├── errors.py
└── ports.py
runtimes/
├── codex/         # detect.py + smoke.py
├── harness/       # detect.py + smoke.py + patch.py
├── model_http/    # transport.py + discovery.py + generation.py + probe.py
├── mcp.py         # 单文件模块保持平铺
├── processes.py
├── prompts.py
└── platform_probe.py
```

`contracts.py` 放类型与校验，`service.py` 放用例；适配器按生命周期拆分。单文件模块不强行建目录；单个文件约 180 行以内且职责单一时不再拆分。

### 执行模块（已实现基础闭环）

```text
workflow/            # 画布定义
├── contracts.py     # Workflow / Node / Edge
├── service.py       # 保存、校验、revision
└── repository.py    # doc/workflows 文件存储
execution/           # 运行链路
├── contracts.py     # Run / NodeRun / Attempt / Message / Artifact / Event
├── service.py       # 启动、回答、取消、重试、查询
├── engine.py        # 线性调度与状态推进
├── store.py         # doc/runs SQLite
├── events.py        # 事件持久化与 SSE
└── artifacts.py     # 产物写入与契约校验
runtimes/agent/      # 节点内 Agent 运行时
├── graph.py         # Deep Agents、工具循环、ask_user、Skill 挂载
├── messages.py      # LangChain 消息 → 平台消息
├── tracing.py       # Langfuse 回调、凭据脱敏
├── models.py        # 模型连接 → LangChain ChatModel
└── mcp.py           # MCP 配置 → MultiServerMCPClient
```

这些模块已实现基础闭环：支持线性链路、手动运行、MCP 工具、人工提问、手动重试、SQLite 运行记录和 SSE；条件/并行、调度和自动恢复仍未实现。设计见[第一版执行链路设计](../superpowers/specs/2026-12-01-v1-execution-design.md)。

已有逻辑架构中的交接、人工交互和恢复等职责，后续按产品上下文新增模块，沿用同一文件夹与契约/行为分离模式，当前不为这些职责生成空类或额外包。

## 5. 状态与数据边界

- 链路定义可复用；每次执行创建独立 Run。
- Run 固定所用定义版本；NodeRun 和 Attempt 记录节点状态及尝试。
- 正式产物、消息、日志、检查点分别管理。
- 前端展示状态，持久化记录支撑执行推进和恢复。
- 底层会话通过适配器关联，不取代平台运行记录。
- 配置中心使用 doc/config/ 下的本地文件，private/ 与 logs/ 分别保存私密数据与日志，遵循[本地目录约定](../../doc/README.md)。现有 docs/ 目录继续保存项目文档。
- 配置中心不引入数据库；执行链路使用 `doc/runs/runs.sqlite3` 保存运行记录，产物正文仍落在文件。

具体对象定义参见 [架构与核心概念](../../AsomForge-项目说明与架构设计.md)。

## 6. 当前交付范围

配置中心前后端、文件仓储、导入、连接检查、第一版线性 Agent 执行、SQLite 运行记录和对应测试已落地；相关入口和命令见 README。

第一阶段配置中心闭环已完成；第一版执行链路已实现基础闭环。Tool 仍只保留导航和目录；条件/并行、定时调度、自动恢复和外部运行平台接入尚未实现，当前目录不表示这些能力已经可用。

已经提供前后端依赖锁文件、OpenAPI 和生成接口类型；第一版执行引擎与 SQLite 运行记录已引入。定时调度、数据库迁移和部署脚本尚未引入。
