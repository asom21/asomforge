# ADR 0006：采用 server/ 与 ui/ 两个应用根

<!-- 记录前后端应用根、单一 Python 包与目录迁移的结构决策。 -->

- 状态：已采纳并完成迁移
- 日期：2026-12-10
- 影响范围：仓库目录结构、Python 导入路径、启动与检查命令、前端目录名、文档与 OpenAPI 位置

## 背景

原结构把 Python 后端放在 `backend/`，TypeScript 前端放在 `frontend/`。随着配置、画布与执行模块稳定，`backend/` 内部已按 `configuration/`、`workflow/`、`runner/`、`adapters/`、`infrastructure/`、`server/` 分层，外层目录不再表达额外信息，只增加一层路径。

Paperclip 采用 `server/`（后端应用根）与 `ui/`（前端应用根），代码放在各自的 `src/` 下，另用 `packages/*` 承载共享包。AsomForge 希望对齐这种应用边界，同时保持单一 Python 命名空间和两种语言各自的工具链。跨语言共享只有导出的 OpenAPI，没有可共享的 TypeScript/Python 运行时代码。

迁移过程中曾尝试把 Python 模块直接平铺到仓库根。该形态虽然让模块在根目录可见，但使仓库根同时充当工作区和 Python 命名空间，`runner`、`server` 等通用名进入顶层导入，也无法为未来的 CLI 或插件包提供稳定的应用边界，因此未采用。

## 决策

- 前端应用根改为 `ui/`，包名同步为 `asomforge-ui`；`ui/package.json` 的 `api:generate` 读取 `server/openapi.json`。
- Python 应用根为 `server/`，单一包位于 `server/src/asomforge/`，内部保留现有模块分层：`configuration/`、`workflow/`、`runner/`、`adapters/`、`infrastructure/`、`server/routes/`。
- `server/src/asomforge/main.py` 是组合根，`server/src/asomforge/__main__.py` 提供 `uv run --project server python -m asomforge` 入口；导入统一使用 `asomforge.*` 前缀。
- `server/src/asomforge/export_openapi.py` 把契约写到 `server/openapi.json`，不再依赖执行命令时的当前目录。
- `pyproject.toml`、`uv.lock`、`openapi.json` 与测试目录 `tests/` 放入 `server/`；Hatch 只打包 `src/asomforge` 一个包。
- 后端继续提供仓库根 `ui/dist/` 静态页面；数据根目录仍为 `doc/`，运行数据与工作区路径不变。
- 不保留旧路径的软链接或转发脚本，所有命令、文档、静态挂载与生成脚本一次改完。
- 当前不引入 `packages/`、uv workspace 或 pnpm workspace；等出现插件 SDK、CLI 或第二个可复用包时，再与 `server/`、`ui/` 平级新增。
- 本轮不引入自动模块边界检查，依赖方向继续由 `AGENTS.md` 约定和代码审查保证。

## 后果

- 正面：仓库根只保留文档、本地数据与两个应用根；Python 命名空间稳定；uv 与 pnpm 各自有明确的项目根；未来 CLI 或共享包可直接作为兄弟目录加入。
- 代价：命令需要 `--project server`，路径多一层 `src/`；迁移涉及全部导入路径、测试、文档与生成脚本。
- 外部契约：HTTP 接口、SSE 事件、落盘格式与运行数据路径不变；OpenAPI 内容不变，仅位置改为 `server/openapi.json`。
- 文档：更新 README、AGENTS、工程结构与相关说明；[ADR 0001](./0001-module-first-backend.md) 的模块划分继续有效，仅包位置变化。

## 备选方案

- 保留 `backend/` 与 `frontend/`：改动最小，但目录语义与参照物不一致。
- Python 模块平铺到仓库根：模块可见，但根目录承担 Python 命名空间，通用导入名有冲突风险，且不利于后续增加 CLI 或插件包；已作为迁移中间态验证并放弃。
- 根级 `asomforge/` 单包 + `ui/`：命名空间与根目录都较干净，但根目录仍是 Python 项目根，缺少 `server` 应用边界，不如 `server/` + `ui/` 便于后续扩展。
- 立即改为 uv/pnpm 多包 workspace（`packages/* + server + ui`）：适合已有多个可复用库或多个消费端时；当前只有一份 OpenAPI 共享物，收益不足以抵消两套 workspace 配置与发布流程。
