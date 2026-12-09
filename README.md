# AsomForge

<!-- 说明项目现状、目录、启动方式和验证命令。 -->

**AsomForge 是面向个人本地使用的 Agent 组织与协作平台。** 配置中心管理 Skill、Prompt 与运行平台，运行界面通过画布组织 Agent；实际 Agent 循环交给 Claude Code 和 Codex CLI，平台负责调度、工作区、提问转交、运行记录和产物交接。

## 当前状态

当前已实现配置中心前后端和线性 Workflow 执行：Skill、Prompt 可管理、导入和启停；Claude Code 与 Codex 平台可检测、保存默认模型并执行隔离试运行；运行工作区提供 React Flow 画布、项目工作区绑定、每次 Run 一个 git worktree、CLI 原生会话、提问与权限审批、SQLite 运行记录和 SSE。应用停止时运行标记为中断，重启后使用 CLI 原生会话 ID 手动恢复。定时调度、条件/并行链路和自动恢复尚未实现。

配置中心只保留 Skill、Prompt 和运行平台三个分类。MCP、Tool 与全局大模型资源已删除，不做兼容迁移；模型候选由平台适配器声明，认证由各 CLI 自己管理。

## 项目资料

- [项目介绍](./AsomForge-项目介绍.md)：面向初次了解项目的读者。
- [项目说明与架构设计](./AsomForge-项目说明与架构设计.md)：产品边界、逻辑架构与核心概念。
- [工程结构](./docs/architecture/project-structure.md)：目录职责和模块依赖方向。
- [系统全景架构](./docs/architecture/final-architecture.html)：最终形态的五层架构全景图（另有 PNG 版本）。
- [本地数据目录](./doc/README.md)：配置、私密数据和日志的固定目录约定。
- [技术路线](./docs/decisions/technology-direction.md)：已选择的语言方向与待确认的技术建议。
- [ADR 0005：CLI 执行内核](./docs/decisions/0005-cli-agent-control-plane.md)：以 Claude Code / Codex 原生会话为执行内核的决策记录。
- [第一版执行链路设计](./docs/superpowers/specs/2026-12-01-v1-execution-design.md)：旧执行链路设计，仅保留作历史参考。
- [Agent 开发协作规范](./AGENTS.md)：后续代码助手需要遵循的项目约定。

## 目录

```text
AsomForge/
├── README.md
├── AGENTS.md
├── .gitignore
├── .editorconfig
├── AsomForge-项目介绍.md
├── AsomForge-项目说明与架构设计.md
├── frontend/                 # TypeScript 前端
│   ├── README.md
│   ├── src/
│   │   ├── app/              # 应用入口与页面组合
│   │   ├── features/
│   │   │   ├── configuration/ # 配置中心
│   │   │   ├── workflows/     # 流程侧栏、React Flow 画布与节点编辑
│   │   │   └── runs/          # 运行详情、对话与产物
│   │   ├── components/       # 通用界面组件
│   │   ├── api/              # 后端接口访问
│   │   └── types/            # 前端类型与接口类型入口
│   ├── public/               # 静态资源
│   └── tests/                # 前端测试
├── backend/                  # Python 后端
│   ├── README.md
│   ├── src/asomforge/
│   │   ├── main.py           # 组装注入
│   │   ├── server/routes/    # HTTP 与事件接口
│   │   ├── configuration/    # 配置中心模块
│   │   │   ├── resources/    # Skill 与 Prompt 契约和用例
│   │   │   ├── platforms/    # 平台设置、模型候选与试运行
│   │   │   ├── imports/      # 导入解析、Skill 包与提交
│   │   │   ├── errors.py
│   │   │   └── ports.py
│   │   ├── workflow/         # Workflow 定义、文件存储与线性校验
│   │   ├── runner/           # Run/NodeRun/Attempt、工作区、SQLite、事件与产物
│   │   ├── infrastructure/   # 文件仓储与平台设置存储
│   │   └── adapters/         # Claude Agent SDK 与 Codex app-server 适配器
│   └── tests/
│       ├── unit/
│       └── integration/
├── doc/                      # 本地数据；除目录说明外不提交
│   ├── README.md             # 固定目录与保存约定
│   ├── config/               # 按资源类型保存配置与资源
│   ├── private/              # 本机私密数据
│   └── logs/                 # 本地应用日志
└── docs/
    ├── README.md
    ├── architecture/         # 工程与系统设计
    ├── decisions/            # 技术选型和决策记录
    └── contracts/            # 接口与产物契约说明
```

空目录通过 `.gitkeep` 保留，添加实际文件后可移除对应占位文件。

## 技术方向

采用 React、TypeScript、Vite、React Flow 前端与 Python、FastAPI、Pydantic 后端，在一个仓库中维护。Agent 执行使用 Claude Agent SDK 和 `codex app-server`，平台不再维护自己的模型客户端、MCP 客户端或 Agent 循环。pnpm 与 uv 分别管理依赖，版本由锁文件固定。

当前交付面向个人电脑运行，不建设登录、注册、多用户或租户体系。界面、后端、CLI 会话和运行记录都在本地；配置中心使用 doc/ 下的文件，运行记录使用 doc/runs SQLite。本地应用停止时 CLI 进程结束，运行标记为中断，重启后手动恢复。

每条 Workflow 绑定一个项目工作区。默认每次 Run 创建一个 git worktree 并共享给全部节点；非 git 项目或选择共享模式时直接写入项目目录。节点可以逐次审批工具权限，或使用全自动模式。

## 开发与启动

需要 Node.js 22.12+、pnpm 10、Python 3.12+ 与 uv。默认开发方式为前后端分开运行：前端使用 5174 端口，后端使用 8001 端口；8000 不作为本项目端口。

首次在项目根目录安装依赖：

```powershell
pnpm --dir frontend install --frozen-lockfile
uv sync --project backend --locked --link-mode copy
```

在项目根目录打开两个终端，分别启动服务。

终端一，启动后端：

```powershell
uv run --project backend python -m asomforge --port 8001
```

终端二，启动前端：

```powershell
pnpm --dir frontend dev -- --port 5174
```

浏览器打开 http://127.0.0.1:5174。前端支持热更新，`/api` 请求由 Vite 代理到 http://127.0.0.1:8001；后端接口文档位于 http://127.0.0.1:8001/docs。端口被占用时应调整启动参数，不停止其他本地服务。

两个服务默认只监听本机。后端数据根目录为 doc/，可用 `--data-dir`、`--port` 调整；修改后端端口时，也需同步调整 frontend/vite.config.ts 中的 API 代理目标。

运行事件当前写入 SQLite 并通过 SSE 提供。自托管 Langfuse 部署保留，后续按需从适配器事件转发；未接入时不影响执行。部署与访问方式见 [ADR 0004](./docs/decisions/0004-self-hosted-langfuse-observability.md)。

生产构建可执行 `pnpm --dir frontend build`，构建产物由后端一并提供，此时可直接访问后端地址；该方式不提供前端开发热更新。

常用验证命令：

```powershell
uv run --project backend pytest backend/tests -q
uv run --project backend ruff check backend/src backend/tests
pnpm --dir frontend test
pnpm --dir frontend typecheck
pnpm --dir frontend format:check
pnpm --dir frontend build
```

导入格式、检查范围与数据备份见[配置中心使用说明](./docs/configuration-center.md)。

## 产品范围

- 配置中心和运行界面是两大产品入口；运行界面包含画布与运行详情。
- 用户在画布上组织 Agent，平台按定义推进工作。
- 通过正式产物及约定格式自动进行上下游交接。
- 支持任务中的提问、回答及运行历史追溯。
- 支持运行记录、执行尝试、手动重试和基于 CLI 原生会话 ID 的手动恢复；自动恢复、条件/并行链路和定时调度后续实现。
- 不实现自主分派和跨任务长期记忆；MCP 与 Tool 顶层资源已删除，插件能力只保留后续接入位置。
