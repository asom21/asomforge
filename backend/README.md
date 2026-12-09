# 后端

<!-- 说明后端职责、启动配置、接口入口和检查命令。 -->

Python 3.12+、FastAPI、Pydantic。单个本地服务负责配置保存、导入、平台检测、工作区与运行记录；Agent 循环由 Claude Code 和 Codex CLI 执行。配置中心使用本地文件，运行记录使用 SQLite，不引入用户体系、任务队列或常驻 worker。

在本目录执行：

```powershell
uv sync --locked --link-mode copy
uv run python -m asomforge
uv run pytest -q
uv run ruff check src tests
uv run ruff format --check src tests
```

默认监听 http://127.0.0.1:8001，API 文档见 http://127.0.0.1:8001/docs。开发时另开终端按[前端说明](../frontend/README.md)启动 Vite，浏览器访问 http://127.0.0.1:5174，前端将 `/api` 请求代理到本服务。`python -m asomforge --data-dir <目录> --port <端口>` 可覆盖默认位置；修改端口后需同步调整前端 API 代理。生产构建的前端 dist/ 存在时，后端也会提供静态页面。

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| ASOMFORGE_DATA_DIR | 项目 doc/ | 数据根目录；CLI 参数优先 |
| ASOMFORGE_CHECK_TIMEOUT | 20 | 平台检测与试运行总时限，单位秒 |
| ASOMFORGE_IMPORT_LIMIT | 16777216 | 导入文件及解压后内容的大小上限，单位字节 |
| ASOMFORGE_LOG_LEVEL | info | 服务日志等级 |

资源接口在 `/api/configurations/{kind}`，`kind` 只接受 `skills` 和 `prompts`；导入在 `/api/imports/{kind}/preview` 和 `/commit`。平台使用 `/api/platforms` 固定入口：GET 列表、POST `/{platform}/detect` 检测、PUT `/{platform}` 保存、POST `/{platform}/test` 返回 SSE 试运行结果。平台只接受 `claude_code` 和 `codex`。

PATCH `/api/configurations/{kind}/{id}` 接收 `enabled` 布尔值和当前 `revision`，只切换启用状态；保留正文和配套文件，过期版本返回 409。

`configuration/` 是配置中心模块：`resources/`、`platforms/`、`imports/` 各自把契约（`contracts.py`）与用例（`service.py`）分开；`errors.py`、`ports.py` 跨主题共享。`workflow/` 保存画布定义并校验线性图；`runner/` 保存 Run/NodeRun/Attempt、RuntimeRequest、工作区、事件和产物索引；`adapters/` 实现 Claude Agent SDK 与 Codex app-server 会话。`server/routes/` 处理 HTTP/SSE，`infrastructure/` 实现文件仓储与平台设置存储；`main.py` 组装应用并注入适配器。

Workflow 接口在 `/api/workflows`；启动和查询运行使用 `/api/workflows/{id}/runs`、`/api/runs/{id}`；运行事件使用 GET `/api/runs/{id}/events`（SSE，支持 Last-Event-ID）；产物正文使用 GET `/api/runs/{id}/artifacts/{artifact_id}`。运行时回答使用 POST `/api/runs/{id}/answer`（请求体包含 `request_id`、`answers`、`text`、`action`），恢复使用 `/resume`，取消和重试分别使用 `/cancel`、`/nodes/{node_run_id}/retry`。

Workflow 保存为 `doc/workflows/<id>.json`；运行记录在 `doc/runs/runs.sqlite3`；产物在 `doc/runs/<run_id>/artifacts/`；每次 Run 的 worktree 在 `doc/workspaces/<run_id>/`。应用启动时把未完成运行标记为 `interrupted`，恢复由用户手动触发。

更新接口后在本目录执行 `uv run python -m asomforge.export_openapi`，再到前端执行 `pnpm api:generate`。提交 OpenAPI 与生成类型，避免两端手工维护同一份接口结构。

执行架构见 [ADR 0005](../docs/decisions/0005-cli-agent-control-plane.md)。同一数据根目录只运行一个后端实例。
