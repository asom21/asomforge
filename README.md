# AsomForge

<!-- 说明项目现状、目录、启动方式和验证命令。 -->

**AsomForge 是面向个人本地使用的 Agent 组织与协作平台。** 配置中心管理 Skill、Prompt 与运行平台，运行界面通过画布组织 Agent；实际 Agent 循环交给 Claude Code 和 Codex CLI，平台负责调度、工作区、提问转交、运行记录和产物交接。

## 当前状态

当前已实现配置中心前后端和 Workflow 执行：Skill、Prompt 可管理、导入和启停；Claude Code 与 Codex 平台可检测、保存默认模型并执行隔离试运行；运行界面以项目工作区为入口，Workflow 作为全局模板被任意工作区复用。链路是单起点有向图：一个节点可以连出多条边形成并行分支，汇合节点等待所有入边，条件边按上游 JSON 字段决定是否激活。Agent 配置可以保存平台、模型、Prompt、Skill、权限和提问策略，供多个节点引用；每次 Run 在启动时把引用展开为固定快照。工作区中也可以选择一个 Agent 配置发起独立对话：不归属 Run，直接在工作区目录执行，每轮沿用同一 CLI 原生会话，消息与提问授权记录保存在 SQLite。每次 Run 绑定一个工作区，默认使用托管目录，也可以登记本地项目；git 项目默认创建独立 worktree。每个节点运行拥有持久对话线程，新运行默认新建线程，也可以显式沿用同一工作区和模板的历史运行对话。运行支持 CLI 原生会话、提问与权限审批、节点完成确认、SQLite 运行记录和 SSE；收件箱汇总待回答、待确认和失败的节点，点击即可回到对应运行。节点结束默认停在“待确认”，通过后进入下一节点，也可以填写修改意见在同一会话中继续。应用停止时运行标记为中断，重启后自动尝试用 CLI 原生会话 ID 恢复一次，也可以手动恢复；可用 `ASOMFORGE_AUTO_RECOVER=0` 关闭自动恢复。项目可以配置固定间隔或 cron 定时触发，应用运行期间自动启动模板，每个触发还有本机 Webhook 地址可立即启动一次运行；应用停止期间定时任务不执行。循环链路和插件接入尚未实现。

配置中心保留 Skill、Prompt 和运行平台三个可用分类，并提供尚未实现的插件占位入口。MCP、Tool 与全局大模型资源已删除，不做兼容迁移；模型候选由平台适配器声明，认证由各 CLI 自己管理。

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
├── server/                   # Python 应用根
│   ├── pyproject.toml        # Python 项目与检查工具配置
│   ├── uv.lock               # 后端依赖锁文件
│   ├── openapi.json          # 后端导出的接口契约
│   ├── src/asomforge/
│   │   ├── main.py           # 组合根：组装注入
│   │   ├── configuration/    # 配置中心模块
│   │   │   ├── resources/    # Skill 与 Prompt 契约和用例
│   │   │   ├── platforms/    # 平台设置、模型候选与试运行
│   │   │   ├── imports/      # 导入解析、Skill 包与提交
│   │   │   ├── errors.py
│   │   │   └── ports.py
│   │   ├── agent/            # 可复用 Agent 配置与 Skill 引用校验
│   │   ├── workflow/         # 全局 Workflow 模板、文件存储与有向图校验
│   │   ├── workspace/        # 默认工作区、项目工作区登记与目录解析
│   │   ├── runner/           # Run/NodeRun/Attempt、执行目录、SQLite、事件与产物
│   │   ├── infrastructure/   # 文件仓储与平台设置存储
│   │   ├── adapters/         # Claude Agent SDK 与 Codex app-server 适配器
│   │   └── server/routes/    # HTTP 与事件接口
│   └── tests/                # 后端单元与集成测试
├── ui/                       # TypeScript 前端应用根
│   ├── README.md
│   ├── src/
│   │   ├── app/              # 应用入口与页面组合
│   │   ├── features/
│   │   │   ├── configuration/ # 配置中心
│   │   │   ├── workflows/     # 项目工作区、全局模板、React Flow 画布与节点编辑
│   │   │   └── runs/          # 运行详情、对话与产物
│   │   ├── components/       # 通用界面组件
│   │   ├── api/              # 后端接口访问
│   │   └── types/            # 前端类型与接口类型入口
│   ├── public/               # 静态资源
│   └── tests/                # 前端测试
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

Workflow 是全局模板，不绑定项目。工作区分为默认托管工作区和用户登记的项目工作区；每次 Run 选择一个工作区，同一模板可以在不同项目中复用。Agent 配置保存可复用的角色定义，节点可以引用配置，也可以内联填写；Run 启动时固定解析后的节点配置。git 项目默认创建一个 worktree 并共享给全部节点；非 git 项目或选择共享模式时直接写入项目目录。节点可以逐次审批工具权限，或使用全自动模式。

## 开发与启动

需要 Node.js 22.12+、pnpm 10、Python 3.12+ 与 uv。默认开发方式为前后端分开运行：前端使用 5174 端口，后端使用 8001 端口；8000 不作为本项目端口。

首次在项目根目录安装依赖：

```powershell
pnpm --dir ui install --frozen-lockfile
uv sync --project server --locked --link-mode copy
```

在项目根目录打开两个终端，分别启动服务。

终端一，启动后端：

```powershell
uv run --project server python -m asomforge --port 8001
```

终端二，启动前端：

```powershell
pnpm --dir ui dev -- --port 5174
```

浏览器打开 http://127.0.0.1:5174。前端支持热更新，`/api` 请求由 Vite 代理到 http://127.0.0.1:8001；后端接口文档位于 http://127.0.0.1:8001/docs。端口被占用时应调整启动参数，不停止其他本地服务。

两个服务默认只监听本机。后端数据根目录为 doc/，可用 `--data-dir`、`--port` 调整；修改后端端口时，也需同步调整 ui/vite.config.ts 中的 API 代理目标。

运行事件当前写入 SQLite 并通过 SSE 提供。自托管 Langfuse 部署保留，后续按需从适配器事件转发；未接入时不影响执行。部署与访问方式见 [ADR 0004](./docs/decisions/0004-self-hosted-langfuse-observability.md)。

生产构建可执行 `pnpm --dir ui build`，构建产物由后端一并提供，此时可直接访问后端地址；该方式不提供前端开发热更新。

常用验证命令：

```powershell
uv run --project server pytest server/tests -q
uv run --project server ruff check server/src server/tests
uv run --project server ruff format --check server/src server/tests
pnpm --dir ui test
pnpm --dir ui typecheck
pnpm --dir ui format:check
pnpm --dir ui build
```

更新接口后执行 `uv run --project server python -m asomforge.export_openapi`，再执行 `pnpm --dir ui api:generate`；提交 OpenAPI 与生成类型，避免两端手工维护同一份接口结构。

导入格式、检查范围与数据备份见[配置中心使用说明](./docs/configuration-center.md)。

## 接口与数据

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| ASOMFORGE_DATA_DIR | 项目 doc/ | 数据根目录；CLI 参数优先 |
| ASOMFORGE_CHECK_TIMEOUT | 20 | 平台检测与试运行总时限，单位秒 |
| ASOMFORGE_TRIGGER_POLL_SECONDS | 30 | 定时触发轮询间隔，单位秒 |
| ASOMFORGE_AUTO_RECOVER | 1 | 重启后自动恢复被中断且保存了原生会话的运行；设为 0 关闭 |
| ASOMFORGE_IMPORT_LIMIT | 16777216 | 导入文件及解压后内容的大小上限，单位字节 |
| ASOMFORGE_LOG_LEVEL | info | 服务日志等级 |

资源接口在 `/api/configurations/{kind}`，`kind` 只接受 `skills` 和 `prompts`；导入在 `/api/imports/{kind}/preview` 和 `/commit`。平台使用 `/api/platforms` 固定入口：GET 列表、POST `/{platform}/detect` 检测、PUT `/{platform}` 保存、POST `/{platform}/test` 返回 SSE 试运行结果。平台只接受 `claude_code` 和 `codex`。

PATCH `/api/configurations/{kind}/{id}` 接收 `enabled` 布尔值和当前 `revision`，只切换启用状态；保留正文和配套文件，过期版本返回 409。

工作区接口在 `/api/workspaces`，支持列表、创建、编辑和删除；默认工作区固定为 `default`，不能删除。Agent 配置接口在 `/api/agents`，支持列表、创建、编辑和删除，被流程模板引用时拒绝删除。Workflow 模板接口在 `/api/workflows`；启动和查询运行使用 `/api/workflows/{id}/runs`、`/api/runs/{id}`，启动请求可携带 `workspace_id` 和 `continue_run_id`；运行列表可用 `workspace_id` 或 `workflow_id` 筛选。节点对话线程使用 GET `/api/conversations` 查询，GET `/api/conversations/{id}` 读取线程及全部消息。独立对话使用 `/api/chats`：POST 创建、GET 按 `workspace_id` 列表、GET `/{id}` 读取消息与待处理请求，POST `/{id}/messages` 发送消息、`/{id}/answer` 回答提问或授权、`/{id}/cancel` 停止回合，DELETE 删除线程。收件箱使用 GET `/api/inbox`，可按 `workspace_id` 筛选。定时触发使用 `/api/triggers`，支持列表、创建、编辑和删除；草稿可用 `schedule_type=interval|cron`、`interval_minutes` 或五段 `cron` 配置排期。每个触发带有 `webhook_token`，POST `/api/triggers/hooks/{token}` 会按该触发的模式和输入立即启动一次普通 Run（停用时返回 409）。运行事件使用 GET `/api/runs/{id}/events`（SSE，支持 Last-Event-ID）；产物正文使用 GET `/api/runs/{id}/artifacts/{artifact_id}`。运行时回答使用 POST `/api/runs/{id}/answer`（请求体包含 `request_id`、`answers`、`text`、`action`），恢复使用 `/resume`，取消和重试分别使用 `/cancel`、`/nodes/{node_run_id}/retry`。

Agent 配置保存为 `doc/agents/<id>.json`；定时触发保存为 `doc/triggers/<id>.json`；Workflow 保存为 `doc/workflows/<id>.json`；工作区登记保存在 `doc/workspaces/projects/<id>.json`，默认工作区目录在 `doc/workspaces/default/`；运行记录、节点对话线程和消息在 `doc/runs/runs.sqlite3`；产物在 `doc/runs/<run_id>/artifacts/`；每次 Run 的 worktree 在 `doc/workspaces/<run_id>/`。应用启动时把未完成运行标记为 `interrupted`，恢复由用户手动触发。

执行架构见 [ADR 0005](./docs/decisions/0005-cli-agent-control-plane.md)；应用根结构见 [ADR 0006](./docs/decisions/0006-server-ui-app-roots.md)。同一数据根目录只运行一个后端实例。

## 产品范围

- 配置中心和运行界面是两大产品入口；运行界面以项目工作区为入口，包含全局模板、画布与运行详情。
- 用户在画布上组织 Agent，平台按定义推进工作；同一模板可以被多个工作区复用，同一 Agent 配置可以被多个节点引用。
- 通过正式产物及约定格式自动进行上下游交接。
- 支持任务中的提问、回答及运行历史追溯；节点对话线程会持久保存，新运行默认新建，也可以显式沿用历史运行。
- 收件箱汇总待回答、待确认和失败的节点，作为跨工作区的处理入口。
- 支持运行记录、执行尝试、手动重试、并行分支与 JSON 条件边、固定间隔/cron 定时触发、Webhook 入口，以及基于 CLI 原生会话 ID 的手动与自动恢复；循环链路和插件接入后续实现。
- 不实现自主分派和跨任务长期记忆；MCP 与 Tool 顶层资源已删除，插件能力只保留后续接入位置。
