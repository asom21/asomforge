# 前端

<!-- 说明前端职责、工具配置、开发启动和构建方法。 -->

React、TypeScript、Vite；使用浏览器原生 dialog 和轻量图标组件。配置以服务端文件为准，前端不在 localStorage 中保存配置或凭据。

在本目录执行：

```powershell
pnpm install --frozen-lockfile
pnpm dev
pnpm typecheck
pnpm format:check
pnpm build
```

开发时先按[根目录说明](../README.md)启动后端，再在本目录执行 `pnpm dev`，打开 http://127.0.0.1:5174。开发服务只绑定本机，固定使用 5174 端口；端口占用时报错，不自动切换。`/api` 代理到 http://127.0.0.1:8001。生产构建输出 dist/，由后端提供。修改接口后先在仓库根目录执行 `uv run --project server python -m asomforge.export_openapi`，再执行 `pnpm api:generate`。

前端仅在 localStorage 中保存 `asomforge.theme` 主题偏好：首次跟随系统，右上角按钮可切换并记住选择；浏览器禁用存储时仍能在本次会话内切换。浅色与深色覆盖资源页面、编辑导入、组织画布与运行界面。渐变限于重点元素，普通交互过渡约 150–200ms；主题切换以按钮中心为圆心，约 550ms 向外展开新主题。系统开启减少动态或浏览器不支持视图过渡时，主题直接切换；画布中的呼吸、交接旅行和路径动画同样遵循 `prefers-reduced-motion`。

主题与事件流行为使用 Node 自带测试运行器，在本目录执行 `pnpm test`（或 `node --experimental-strip-types --test tests/*.test.ts`）。接口类型由 OpenAPI 生成，配置和密钥不会进入 localStorage。

平台试运行的 running/终态类型直接使用生成的 OpenAPI 结构；组件用 status 收窄后读取最终元数据。运行时请求根据 kind 显示提问或授权选项，提交后继续同一 CLI 会话。后端不返回 pending_question，旧模型/MCP 页面和检查入口已删除。

以下配置保持标准 JSON 格式，用途在此记录：

| 文件             | 用途                                             |
| ---------------- | ------------------------------------------------ |
| package.json     | 声明前端依赖、包管理工具和开发构建命令。         |
| tsconfig.json    | 配置 TypeScript 的类型检查、模块解析和编译约束。 |
| .prettierrc.json | 统一前端代码的引号、换行和排版规则。             |

- app/：应用组合、顶层导航（收件箱、工作区、Agent 组织、定时任务、配置中心）与页面状态。
- features/configuration/：Skill/Prompt 列表、编辑、导入，平台检测与试运行，以及插件占位页。
- features/organizations/：Agent 组织模板列表与画布编辑。
- features/workspaces/：工作区侧栏、工作区首页、组织实例页、成员只读对话、独立对话与安装实例弹窗。
- features/workflows/：React Flow 画布、Agent 成员卡片、自定义交接边与动画、节点编辑、Agent 配置管理弹窗与工作区弹窗。
- features/runs/：运行画布、运行概览、节点详情与验收/上限/重试、提问回答、交接详情与时间线、产物预览。
- features/schedules/：定时任务表格、编辑弹窗与 Webhook 地址。
- features/inbox/：收件箱列表与筛选。
- components/：通用弹层与确定性渐变头像。
- api/：统一请求入口、组织/实例/运行/定时任务请求与 OpenAPI 生成类型。
- styles/：基础、页面、编辑弹层、配置中心和工作区样式。

Skill 和 Prompt 共用筛选表格与导入流程，新建和编辑使用弹窗；运行平台使用 Claude Code、Codex 两个固定条目和独立设置弹窗，展示程序检测、默认模型和试运行结果。保存失败保留输入；离开未保存的编辑区会提醒。

组织画布支持节点拖动、连线、成员配置与 Agent 配置引用；成员卡片展示由配置 ID 确定性生成的渐变头像与角色首字。运行画布展示节点访问状态与次数、交接次数徽标、沿单向边流动的交接动画和事件时间线，并通过 SSE 增量刷新；中断的任务可以手动恢复，节点可验收、要求修改、确认继续上限或重试。定时任务跨工作区管理，实例忙碌时跳过并记录。
