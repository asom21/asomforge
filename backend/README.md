# 后端

<!-- 说明后端职责、启动配置、接口入口和检查命令。 -->

Python 3.12+、FastAPI、Pydantic。单个本地服务负责配置保存、导入、检查和线性 Agent 执行；配置中心不引入数据库，运行记录使用 SQLite；不引入用户体系、任务队列或独立 worker。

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
| ASOMFORGE_CHECK_TIMEOUT | 20 | 每次检查总时限，单位秒，包含排队时间 |
| ASOMFORGE_CHECK_CONCURRENCY | 3 | 同时执行的检查数；需为正整数 |
| ASOMFORGE_IMPORT_LIMIT | 16777216 | 导入文件及解压后内容的大小上限，单位字节 |
| ASOMFORGE_NODE_TIMEOUT | 600 | 单个 Agent 节点的实际执行超时，单位秒；等待回答不计入 |
| ASOMFORGE_LOG_LEVEL | info | 服务日志等级 |

资源接口在 `/api/configurations/{kind}`；导入在 `/api/imports/{kind}/preview` 和 `/commit`；检查使用 POST `/api/configurations/{kind}/{id}/check`，返回 SSE。客户端断开后取消检查并释放连接、子进程。Tool 与运行平台不属于配置资源类型；运行平台使用 `/api/platforms` 固定入口。

模型发现使用 POST `/api/model-connections/discover`，返回可勾选的候选模型；草稿测试使用 POST `/api/model-connections/test`，只临时返回 SSE 结果。已保存单模型测试使用 POST `/api/configurations/models/{id}/test`，携带 revision、model_id 和可选 reasoning_effort；`/check` 入口测试默认模型。只有保存版本仍匹配时写入每模型结果。测试发送固定文本，不提供工具、不自动重试；最大输出预算 1024，响应解压后限制 4MiB。发现/测试共享超时和并发限制；断开时取消上游 HTTP。

`configuration/checks/contracts.py` 定义 CheckOutcome、CheckResult、MCP/模型详情和 CheckRunningEvent；`configuration/checks/service.py` 负责检查编排。适配器返回结论模型，用例层补齐元数据并在登记前验证；平台继续返回 PlatformTestResult。共享 SSE 在输出边界再次校验并统一 JSON 序列化，OpenAPI 的 text/event-stream 声明 data 帧内 JSON 的进行中/终态联合。内部异常仅返回安全 internal_error、不登记结果；断开和取消释放任务，日志不回显异常原文。旧单模型字段、旧平台资源条目和旧检查详情不再兼容读取；严格详情校验仍保留，不自动修改本地文件。

PATCH `/api/configurations/{kind}/{id}` 接收 `enabled` 布尔值和当前 `revision`，只切换启用状态；保留正文、配套文件和凭据，过期版本返回 409。缺少 enabled 字段时按当前格式默认值读取为启用。

`configuration/` 是配置中心模块：`resources/`、`checks/`、`models/`、`platforms/`、`imports/` 各自把契约（`contracts.py`）与用例（`service.py`）分开；`errors.py`、`ports.py` 跨主题共享。`workflow/` 保存画布定义并校验线性图；`execution/` 保存 Run/NodeRun/Attempt、事件和产物索引，`runtimes/agent/` 使用 LangGraph、LangChain 模型适配器和 MCP 工具执行节点。`api/` 处理 HTTP/SSE，`infrastructure/` 实现文件仓储与平台设置存储；`main.py` 组装应用并注入适配器。worker/ 仍是后续执行阶段的预留目录。

Workflow 接口在 `/api/workflows`；启动和查询运行使用 `/api/workflows/{id}/runs`、`/api/runs/{id}`；运行事件使用 GET `/api/runs/{id}/events`（SSE，支持 Last-Event-ID）；产物正文使用 GET `/api/runs/{id}/artifacts/{artifact_id}`；回答、取消和重试分别使用 `/answer`、`/cancel`、`/retry`。Workflow 保存为 `doc/workflows/<id>.json`；运行记录在 `doc/runs/runs.sqlite3`；产物在 `doc/runs/<run_id>/artifacts/`；LangGraph checkpointer 在 `doc/runs/checkpoints.sqlite3`。

更新接口后在本目录执行 `uv run python -m asomforge.export_openapi`，再到前端执行 `pnpm api:generate`。提交 OpenAPI 与生成类型，避免两端手工维护同一份接口结构。

检查与限制见[配置中心说明](../docs/configuration-center.md)，执行链路设计见[第一版执行链路设计](../docs/superpowers/specs/2026-12-01-v1-execution-design.md)。同一数据根目录只运行一个后端实例。
