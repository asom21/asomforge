# AsomForge

<!-- 说明项目现状、目录、启动方式和验证命令。 -->

**AsomForge 是面向个人本地使用的 Agent 组织与协作平台。** 配置中心管理 Skill、Prompt 与运行平台；用户在全局“Agent 组织”中定义可版本化的组织模板（成员与协作图），将其安装到工作区成为组织实例后启动任务。实际 Agent 循环交给 Claude Code 和 Codex CLI，平台负责组织协作图执行、节点持久会话、交接生效、验收与上限、工作区、运行记录和定时任务。

## 当前状态

当前已实现配置中心前后端、工作区与组织实例、组织协作执行、独立对话、定时任务、收件箱和桌面应用入口：

- Skill、Prompt 可管理、导入和启停；Claude Code 与 Codex 平台可检测、保存默认模型并执行隔离试运行。
- 顶层入口为收件箱、工作区、Agent 组织、定时任务与配置中心。Agent 配置保存平台、模型、Prompt、Skill、权限和提问策略，并在创建或更新时自动生成 Agent 名片（角色、简介、能力、需要输入、产出与交接提示）；人不能直接编辑名片。Agent 配置被组织模板或独立对话引用时不能删除。
- 组织模板是全局可复用定义，带 revision；协作图要求单起点、全部可达、无自环、同一有序对只有一条边，允许成环，不包含条件边或产物契约。组织成员引用 Agent 配置或内联声明配置，组织成员固定使用 Claude Code。
- 组织实例安装在工作区中，固定所安装的模板快照，并拥有稳定的组织工作树：git 项目使用独立 worktree 与分支，非 git 项目共享工作区目录且同一工作区只能安装一个实例。模板更新后需要显式升级实例；删除实例前检查工作树是否有未提交修改，移除 worktree 时保留分支。
- 每个任务启动时固定组织模板、名片和解析后的成员配置。节点通过平台注入的 `handoff(target, summary, inputs)` 工具向直接下游提出交接建议；同一目标重复调用以最后一次为准，非法目标返回工具错误。有出边的节点必须至少提交一次交接，否则自动纠正最多 2 次后失败。交接建议在回合结束且验收通过后才生效；上游正式产物自动附带给下游，下游输入包含发送方名片、摘要、输入和产物正文。
- 同一组织实例中同一成员的所有访问共享同一个持久节点对话和原生会话；界面中以只读方式查看。独立对话使用工作区根目录，不创建 worktree，每轮沿用同一原生会话，不产生正式产物。
- 同一实例同时只允许一个活动任务；忙碌时接口和 Webhook 拒绝启动，定时任务跳过并记录。单次任务默认每条有向边最多交接 3 次、最多 50 次节点激活；超过时暂停到收件箱等待确认，确认后增加额度。失败会结束整个任务并取消其他活动访问，重试保留旧尝试。
- 完成后需要确认的节点停在“待确认”；通过后交接生效，填写修改意见则丢弃本轮交接建议并在同一会话中重做。
- 应用停止时未完成任务标记为中断；重启后对保存了原生会话的中断任务自动尝试恢复一次（可用 `ASOMFORGE_AUTO_RECOVER=0` 关闭），会话无法恢复时自动开启新会话并显示提示。节点对话线程与历史运行不会自动注入新任务。
- 定时任务管理跨工作区的固定间隔或五段 cron 启动配置，绑定组织实例、输入和启用状态；每个任务提供本机 Webhook 地址，可立即启动一次普通任务。应用停止期间不执行，重启后到期触发补跑一次。
- 收件箱汇总待回答、待验收、上限暂停和失败的节点；运行事件写入 SQLite 并通过 SSE 推送到界面。插件接入尚未实现。
- 桌面应用（`python -m asomforge.desktop` 或打包后的 `AsomForge.exe`）提供系统窗口与托盘常驻：关闭窗口隐藏到托盘继续运行，托盘“退出”才停止；单实例，再次启动聚焦已有窗口；托盘菜单含显隐主窗口、开机自启（写当前用户 Run 项，默认关）、打开数据目录与退出。桌面桥提供系统文件夹选择、在资源管理器中打开产物/工作树目录、系统通知与开机自启开关，浏览器模式下这些按钮自动隐藏。桌面默认数据根目录为用户文档目录下的 `AsomForge/data`，不自动迁移已有 `doc/`。

配置中心保留 Skill、Prompt 和运行平台三个可用分类，并提供尚未实现的插件占位入口。MCP、Tool 与全局大模型资源已删除，不做兼容迁移；模型候选由平台适配器声明，认证由各 CLI 自己管理。

## 项目资料

- [项目介绍](./AsomForge-项目介绍.md)：面向初次了解项目的读者。
- [项目说明与架构设计](./AsomForge-项目说明与架构设计.md)：产品边界、逻辑架构与核心概念。
- [工程结构](./docs/architecture/project-structure.md)：目录职责和模块依赖方向。
- [领域术语](./GLOSSARY.md)：组织、实例、交接、访问、定时任务等统一命名。
- [本地数据目录](./doc/README.md)：配置、私密数据和日志的固定目录约定。
- [技术路线](./docs/decisions/technology-direction.md)：已选择的语言方向与落地决策。
- [ADR 0005：CLI 执行内核](./docs/decisions/0005-cli-agent-control-plane.md)：以 Claude Code / Codex 原生会话为执行内核的决策记录。
- [ADR 0007：直接驱动本机 Claude Code CLI](./docs/decisions/0007-local-claude-code-cli.md)：Claude Code 适配器只检测并驱动本机安装 CLI 的决策记录。
- [ADR 0008：桌面端交付形态](./docs/decisions/0008-desktop-delivery.md)：pywebview + PyInstaller 单进程桌面应用、托盘常驻与数据根目录的决策记录。
- [配置中心使用说明](./docs/configuration-center.md)：导入格式、检查范围与数据备份。
- [Agent 开发协作规范](./AGENTS.md)：后续代码助手需要遵循的项目约定。

## 目录

```text
AsomForge/
├── README.md
├── AGENTS.md
├── desktop/                  # 桌面打包脚本、图标与 PyInstaller spec
│   ├── build_desktop.py      # 一条命令构建前端并打包
│   ├── make_icon.py          # 由界面 favicon 图案生成多尺寸 .ico
│   ├── asomforge.ico         # 窗口、托盘与 exe 图标
│   ├── asomforge.spec        # PyInstaller onedir 配置
│   └── rthook_stdio.py       # 无控制台模式补齐标准流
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
│   │   ├── agent/            # 可复用 Agent 配置与名片自动生成
│   │   ├── organization/     # 组织模板、协作图校验与组织实例
│   │   ├── schedule/         # 定时任务、cron、Webhook 与轮询调度
│   │   ├── workspace/        # 默认工作区与项目工作区登记
│   │   ├── runner/           # Run/节点访问/交接/Attempt、调度、SQLite、事件与产物
│   │   ├── infrastructure/   # 文件仓储与平台设置存储
│   │   ├── adapters/         # 本机 Claude Code CLI 与 Codex app-server 适配器
│   │   ├── desktop/          # 桌面外壳：窗口、托盘、同进程后端、桌面桥、单实例与自启
│   │   └── server/routes/    # HTTP 与事件接口
│   └── tests/                # 后端单元与集成测试
├── ui/                       # TypeScript 前端应用根
│   ├── README.md
│   ├── src/
│   │   ├── app/              # 应用入口、顶层导航与页面组合
│   │   ├── features/
│   │   │   ├── configuration/ # 配置中心
│   │   │   ├── organizations/ # 组织模板列表与画布编辑
│   │   │   ├── workspaces/    # 工作区、组织实例、任务与独立对话
│   │   │   ├── workflows/     # React Flow 画布、节点与边、节点编辑与 Agent 配置
│   │   │   ├── runs/          # 运行画布、验收、提问、上限、产物与时间线
│   │   │   ├── schedules/     # 定时任务表格与编辑
│   │   │   └── inbox/         # 收件箱
│   │   ├── components/       # 通用界面组件与确定性渐变头像
│   │   ├── api/              # 后端接口访问
│   │   ├── desktop.ts        # 桌面桥检测与降级、通知文案与去重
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

采用 React、TypeScript、Vite、React Flow 前端与 Python、FastAPI、Pydantic 后端，在一个仓库中维护。Agent 执行直接驱动本机安装的 Claude Code CLI（stream-json 控制协议）和 `codex app-server`，项目依赖与分发物不包含 Claude Code 本体；平台不再维护自己的模型客户端、MCP 客户端或 Agent 循环。桌面端以 pywebview 窗口 + 同进程 Uvicorn 线程运行，PyInstaller onedir 打包，安装包同样不含 Claude Code / Codex CLI。pnpm 与 uv 分别管理依赖，版本由锁文件固定。

当前交付面向个人电脑运行，不建设登录、注册、多用户或租户体系。界面、后端、CLI 会话和运行记录都在本地；配置中心使用数据根目录（开发模式为仓库 `doc/`，桌面模式默认为 `Documents\AsomForge\data`）下的文件，运行记录使用其中的 `runs` SQLite。本地应用停止时 CLI 进程结束，运行标记为中断，重启后自动尝试恢复一次（也会尝试补跑一次到期定时任务）。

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

两个服务默认只监听本机。后端数据根目录为 doc/，可用 `--data-dir`、`--port` 调整；默认工作区目录位于用户文档目录下的 `AsomForge/default-workspace`，可用 `--workspace-dir` 或 `ASOMFORGE_WORKSPACE_DIR` 覆盖。修改后端端口时，也需同步调整 ui/vite.config.ts 中的 API 代理目标。

运行事件当前写入 SQLite 并通过 SSE 提供。自托管 Langfuse 部署保留，后续按需从适配器事件转发；未接入时不影响执行。部署与访问方式见 [ADR 0004](./docs/decisions/0004-self-hosted-langfuse-observability.md)。

生产构建可执行 `pnpm --dir ui build`，构建产物由后端一并提供，此时可直接访问后端地址；该方式不提供前端开发热更新。

### 桌面应用

桌面应用是单进程外壳：主线程运行 pywebview 窗口，后台线程运行同一 FastAPI 应用，关闭窗口隐藏到托盘继续运行，托盘“退出”才停止；单实例运行，再次启动会前置已有窗口。浏览器开发模式保留，选择文件夹、在资源管理器中打开、打开产物目录等入口只在桌面桥存在时显示。

安装桌面依赖（单独的 `desktop` 可选依赖组，不混入默认后端依赖）：

```powershell
uv sync --project server --extra desktop
```

开发态运行前先构建界面产物，再启动桌面入口：

```powershell
pnpm --dir ui build
uv run --project server --extra desktop python -m asomforge.desktop
```

可选参数：`--data-dir`、`--workspace-dir`、`--ui-dir` 覆盖对应目录，`--autostart` 隐藏主窗口直接驻留托盘（用于验证开机自启行为）。桌面模式数据根目录默认为用户文档目录下的 `AsomForge/data`（`--data-dir` 或 `ASOMFORGE_DATA_DIR` 覆盖，开发模式 `python -m asomforge` 默认仍为仓库 `doc/`）；端口首次优先 17801，被占用时由系统分配，实际端口、窗口位置尺寸与上次选择目录保存在数据根目录的 `desktop-state.json`。桌面运行日志写入数据根目录的 `logs/desktop.log`（数据根不可用时退回 `%LOCALAPPDATA%\AsomForge\desktop.log`），启动失败会弹出系统错误对话框。

打包桌面应用（构建脚本先通过 pnpm 构建 `ui/dist`，再用 PyInstaller onedir 打包，输出 `dist/desktop/AsomForge/AsomForge.exe`；`dist/` 与 `build/` 不提交）：

```powershell
uv run --project server --extra desktop python desktop/build_desktop.py
```

安装包只包含 AsomForge 自身与前端产物，不含 Claude Code 与 Codex CLI；两者仍由用户在本机安装，首次使用前需已安装并登录。重新生成图标可执行 `uv run --project server --extra desktop python desktop/make_icon.py`。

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

## 接口与数据

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| ASOMFORGE_DATA_DIR | 项目 doc/（桌面入口为 文档/AsomForge/data） | 数据根目录；CLI 参数优先 |
| ASOMFORGE_WORKSPACE_DIR | 文档/AsomForge/default-workspace | 默认工作区目录；CLI `--workspace-dir` 优先 |
| ASOMFORGE_UI_DIR | 仓库 ui/dist（冻结包内为包内 ui/dist） | 桌面入口提供前端产物目录；CLI `--ui-dir` 优先 |
| ASOMFORGE_CHECK_TIMEOUT | 20 | 平台检测与试运行总时限，单位秒 |
| ASOMFORGE_SCHEDULE_POLL_SECONDS | 30 | 定时任务轮询间隔，单位秒 |
| ASOMFORGE_AUTO_RECOVER | 1 | 重启后自动恢复被中断且保存了原生会话的任务；设为 0 关闭 |
| ASOMFORGE_IMPORT_LIMIT | 16777216 | 导入文件及解压后内容的大小上限，单位字节 |
| ASOMFORGE_LOG_LEVEL | info | 服务日志等级 |

资源接口在 `/api/configurations/{kind}`，`kind` 只接受 `skills` 和 `prompts`；导入在 `/api/imports/{kind}/preview` 和 `/commit`。平台使用 `/api/platforms` 固定入口：GET 列表、POST `/{platform}/detect` 检测、PUT `/{platform}` 保存、POST `/{platform}/test` 返回 SSE 试运行结果。平台只接受 `claude_code` 和 `codex`。PATCH `/api/configurations/{kind}/{id}` 接收 `enabled` 与当前 `revision`，只切换启用状态。

- 工作区：`/api/workspaces` 支持列表、创建、编辑和删除；默认工作区固定为 `default`，目录由启动配置决定且不能删除。有组织实例、运行记录或独立对话时拒绝删除。
- Agent 配置：`/api/agents` 支持列表、创建、编辑和删除；创建或编辑时自动生成名片，被组织模板或独立对话引用时拒绝删除。
- 组织模板：`/api/organizations` 支持列表、创建、读取、更新与删除；更新需携带 `revision`，被实例引用时拒绝删除。
- 组织实例：`/api/instances` 支持列表、创建、读取、`/{id}/upgrade` 升级模板版本与删除；`DELETE` 支持 `force` 跳过脏工作树检查。
- 任务：`POST /api/instances/{instance_id}/runs` 仅携带标题与输入；`GET /api/runs` 可用 `instance_id` 或 `workspace_id` 筛选；详情为 `GET /api/runs/{id}`，事件流为 `/events`（SSE，支持 Last-Event-ID），产物正文为 `/artifacts/{artifact_id}`。
- 运行操作：`POST /api/runs/{id}/answer` 回答问题；`POST /api/runs/{id}/nodes/{visit_id}/review` 通过或要求修改；`POST /api/runs/{id}/nodes/{visit_id}/limit` 确认突破上限继续；`POST /api/runs/{id}/nodes/{visit_id}/retry` 重试失败节点；`/resume` 手动恢复中断任务；`/cancel` 取消任务。
- 节点对话：`GET /api/conversations` 支持按 `workspace_id`、`instance_id` 筛选；`GET /api/conversations/{id}` 只读查看线程与全部消息。
- 独立对话：`/api/chats` 支持按 `workspace_id` 列表、创建、读取、`/{id}/messages` 发送消息、`/{id}/answer` 回答、`/{id}/cancel` 停止回合与删除。
- 定时任务：`/api/schedules` 支持列表、创建、读取、更新与删除；草稿使用 `schedule_type=interval|cron`、`interval_minutes` 或五段 `cron`，并可设置 `enabled`。`POST /api/schedules/hooks/{token}` 立即启动一次普通任务，实例忙碌或任务停用时返回冲突。
- 收件箱：`GET /api/inbox` 可按 `workspace_id` 筛选，汇总待回答、待验收、上限暂停和失败事项。

Agent 配置保存为 `doc/agents/<id>.json`；组织模板保存为 `doc/organizations/<id>.json`；组织实例保存为 `doc/instances/<id>.json`；定时任务保存为 `doc/schedules/<id>.json`；工作区登记保存在 `doc/workspaces/projects/<id>.json`，默认工作区目录在用户文档目录的 `AsomForge/default-workspace/`（可由 `--workspace-dir` 或 `ASOMFORGE_WORKSPACE_DIR` 覆盖）；运行记录、节点对话线程、交接、消息与事件在 `doc/runs/runs.sqlite3`；正式产物在 `doc/runs/<run_id>/artifacts/`；组织实例的 git worktree 在 `doc/workspaces/instances/<instance_id>/`。

执行架构见 [ADR 0005](./docs/decisions/0005-cli-agent-control-plane.md)；应用根结构见 [ADR 0006](./docs/decisions/0006-server-ui-app-roots.md)；桌面交付见 [ADR 0008](./docs/decisions/0008-desktop-delivery.md)。同一数据根目录只运行一个后端实例。

## 产品范围

- 配置中心和运行界面是两大产品入口；运行界面按工作区组织，Agent 组织是全局模板库。
- 用户在画布上组织 Agent 分工与协作关系，平台按定义推进；同一模板可安装到多个工作区，同一 Agent 配置可被多个成员引用。
- 交接由节点通过 handoff 工具提出，经验收后生效；正式产物为自由文本 Markdown。
- 支持任务中的提问、回答、验收、上限确认与历史追溯；成员对话按实例成员持久保存并以只读方式查看，不作为跨任务长期记忆自动注入新任务。
- 收件箱汇总待回答、待验收、上限暂停和失败节点，作为跨工作区处理入口。
- 支持运行记录、执行尝试、手动重试、成环协作图与重复访问、定时任务与 Webhook、基于原生会话 ID 的自动与手动恢复；插件接入后续实现。
- 不实现自主分派、动态创建协作节点和跨任务长期记忆；MCP 与 Tool 顶层资源已删除，插件能力只保留后续接入位置。
