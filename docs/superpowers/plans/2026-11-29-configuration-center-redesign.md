# 配置中心重构实施计划

> 界面方案已按后续确认调整：左侧分类、右侧筛选表格，编辑使用弹窗，采用暖金色主题。以下旧列表/详情布局记录由 [当前界面约定](../../../DESIGN.md) 取代；业务边界继续适用。

<!-- 说明配置中心重构的实施顺序、主要文件和验证方式。 -->

> **执行约定：** 在当前会话内按任务实施；用户已要求执行且项目明确禁止子 Agent。计划已完成，本轮不自动创建提交。

**目标：** 重做配置中心交互，删除实际冗余逻辑，并让 Codex 与 DeepSeek Harness 的固定设置支持发现、手动配置和真实试运行。

**架构：** React 页面按资源用途呈现；FastAPI 提供固定平台设置与检查接口；Codex App Server 和 DeepSeek Harness 原生命令由隔离适配器驱动。现有文件仓储继续管理 Skill、MCP、Prompt、大模型，不引入新数据库或运行编排服务。

**技术栈：** React、TypeScript、Vite、FastAPI、Pydantic、pytest、Ruff、Prettier。

**设计依据：** [配置中心重构设计](../specs/2026-11-29-configuration-center-redesign.md)。

## 全局约束

- 数据根目录为 `doc/`；不删除已有资源、私密数据或平台原生配置。
- Codex 与 DeepSeek Harness 是本阶段仅有的平台；模型中心仅管理独立 API 连接。
- 保留用户已确认的资源导入、启停、连接测试、取消和错误说明。
- 只删经引用和测试确认已无用的逻辑；不删除文件路径校验、私密字段隔离、原子写、revision 冲突、超时和子进程清理。
- 源码、脚本、样式和文档顶部带一行中文职责说明；按职责拆分，不机械拆小文件。
- 本机开发使用前端 5174、后端 8001；5173 已被其他服务占用，8000 禁用。

---

## 文件职责图

| 文件 | 计划中的职责 |
| --- | --- |
| `backend/src/asomforge/domain/configurations.py` | Skill 清单字段与 Prompt 变量的派生业务规则；资源类型 |
| `backend/src/asomforge/domain/platforms.py` | 固定平台、保存设置及测试结果的契约 |
| `backend/src/asomforge/application/platforms.py` | 固定配置读写、发现与运行服务编排 |
| `backend/src/asomforge/infrastructure/platforms.py` | `doc/config/platforms/` 下的两份本地设置持久化 |
| `backend/src/asomforge/runtimes/platforms.py` | 两平台共用的安装探测结果规范，不做通用启动器配置 |
| `backend/src/asomforge/runtimes/codex.py` | Codex App Server JSON-RPC 生命周期及最小只读试运行 |
| `backend/src/asomforge/runtimes/harness.py` | Harness profile/config 摘要读取及 headless 结构化试运行 |
| `backend/src/asomforge/api/platforms.py` | 固定平台 list / detect / save / test 路由及可取消事件流 |
| `backend/src/asomforge/main.py` | 组装平台 repository、service 和适配器，导出路由 |
| `frontend/src/api/events.ts` | 单一 SSE 解析器，供资源检查与模型测试共用 |
| `frontend/src/api/platforms.ts` | 固定平台请求和 API 类型入口 |
| `frontend/src/features/configuration/platforms/` | Codex 与 Harness 专属设置及测试结果界面 |
| `frontend/src/features/configuration/` | 紧凑的分类、资源列表与详情编辑交互 |
| `frontend/src/styles/` | 统一明暗主题、响应式布局、选中切换及减少动态样式 |
| `AGENTS.md` | 约束重复校验、无依据兜底和无效抽象 |
| `backend/tests/integration/` | 资源契约、平台 API、测试取消和进程生命周期验证 |
| `frontend/tests/` | SSE 与配置表单纯函数的边界验证 |
| `docs/configuration-center.md`、`docs/decisions/technology-direction.md`、`README.md` | 新的使用范围、验证结论、平台支持边界和本机端口 |
| `backend/openapi.json`、`frontend/src/api/schema.d.ts` | 同步后的 HTTP 契约与生成类型 |

## 任务 1：收敛 Skill、Prompt 与检查操作

**改动：** `domain/configurations.py`、`application/configurations.py`、`runtimes/checks.py`、`api/checks.py`、`tests/integration/test_configuration_api.py`、`tests/integration/test_checks.py`。

- [ ] 先添加 API 测试：合法 SKILL.md 只填正文即可保存，响应名与 `skill_name` 来自 frontmatter；缺少 description 仍按标准清单拒绝。
- [ ] 先添加 Prompt 测试：正文 `使用 {{goal}} 和 {{context}}` 保存后返回去重后的变量；缺失或多填变量不需要维护额外声明。
- [ ] 先添加检查 API 测试：Skill / Prompt 的 `/check` 返回明确 404/422，不建立检查记录；MCP 检查仍可调用。
- [ ] 运行三项新测试，确认预期失败后再实现；Pydantic 对 Skill 只暴露 content 并在验证后派生元数据，对 Prompt 派生 variables。
- [ ] 删除 `skill_references` 和 Skill/Prompt 结构检查分支；API 明确只允许 MCP、models、platforms 三类调用真实检查。
- [ ] 运行相关测试，核对旧 Skill 文件、Prompt 数据在读取时可被派生字段兼容，不重写文件。

## 任务 2：固定平台域、存储和 API

**改动：** 新建 `domain/platforms.py`、`application/platforms.py`、`infrastructure/platforms.py`、`api/platforms.py`；调整 `main.py`、`domain/configurations.py`、`api/contracts.py`、平台相关集成测试。

**契约：** `PlatformId = Literal["codex", "deepseek_harness"]`。Codex 设置允许 `executable_path`、`config_dir`、`cwd`；Harness 允许 `executable_path`、`data_dir`、`cwd`、`profile`。发现位置只作为建议值，保存只接受这两种 ID；查询永远返回恰好两项。平台模型摘要只读，不写入模型中心。

**HTTP：** `GET /api/platforms` 返回两项含保存配置与上次检查；`POST /api/platforms/{id}/detect` 自动探测；`PUT /api/platforms/{id}` 以 revision 替换该项设置；`POST /api/platforms/{id}/test` 通过事件流执行真实试运行。

- [ ] 测试首次 GET 稳定返回两个入口且不生成个人绝对路径；读写各自的 `doc/config/platforms/{id}.json`。
- [ ] 测试未知 ID、缺少必要路径、错误 revision 和配置目录不可读返回可恢复错误；不支持创建或删除路由。
- [ ] 测试自动发现未安装时仍允许手工配置路径、保存和测试；环境变量和秘密不得出现在响应或日志中。
- [ ] 测试 PUT 更新 revision、GET 重启重读一致；保存与两份独立 JSON 文件使用现有 `atomic_json`。
- [ ] 保留导入旧 `config/platforms/*.json` 的数据原件；读取时不自动覆盖，前端提示用户迁移到固定入口。
- [ ] 完成平台用例服务及路由，再运行新增 API 测试与现有配置／边界测试。

## 任务 3：实现 Codex 与 Harness 原生适配器

**Codex：** 从手填路径、PATH、Codex Desktop 安装位置探测 `codex.exe`；解析选中 `CODEX_HOME/config.toml` 中 provider/model/wire_api 的安全摘要。通过用户当前版本 `codex app-server` JSON-RPC `initialize` → `thread/start`（独立临时 cwd、只读 sandbox、no approvals）→ `turn/start` 验证完整文本输出 → 关闭进程；不得改写全局配置。

**Harness：** 探测手填可执行文件、PATH 或桌面包内 runtime；`--dump-config` 只解析有效 profile 的 provider 与 model 摘要。调用对应安装版本的 `headless --json` 执行最小文本回复，使用独立临时工作目录及临时 `DSH_HOME`，不读写默认用户会话，不自动增加 tools/plugins。

- [ ] 用假 app-server JSON-RPC 子进程测试握手、正常完成、错误事件、超时和取消；断言子进程终止及调用使用 `read-only`。
- [ ] 用临时 Harness CLI fixture 测试配置摘要、无 profile、错误 JSONL、正常结束与取消，不依赖本机密钥。
- [ ] 实现 Windows `codex.exe app-server` 与 `.cmd` Harness wrapper 的参数传递；进程标准输入使用 JSONL，错误信息不得包含 auth/config 原文。
- [ ] 对 codex app-server stream 和 Harness JSONL 要求明确 terminal event 与文本回复，退出码 0 或版本号单独不计为试运行通过。
- [ ] 用生成时本机 Codex JSON schema 检查必需字段；测试不能只硬编码协议版本而忽略桌面本机实测版本。
- [ ] 逐一在本机 Codex 0.171.0-alpha.13.2 和 Harness 0.2.1-rc.5 上执行真实最小试运行；记录安装、认证、模型、终态和清理，不回显密钥或对话文件。
- [ ] 运行平台测试、check lifecycle 和进程测试。

## 任务 4：重做设置工作区和资源表单

**改动：** `app/App.tsx`、`app/Sidebar.tsx`、`features/configuration/ResourceList.tsx`、`ResourceEditor.tsx`、`catalog.ts`、`forms/ConfigurationFields.tsx`、`forms/values.ts`、独立 `platforms/` 组件及 `styles/`。

- [ ] 配置每个分类搜索匹配的资源项；资源选中后右侧详情显示摘要、状态与操作。新建可直接在详情开始编辑；桌面两列，窄屏列表与详情切换。
- [ ] 移除 Skill/Prompt 行的检查操作、状态列过滤和纯结构检查提示；MCP 保留检查，模型测试入口从行弹窗改为详情内单模型操作。
- [ ] 资源基本信息不重复询问 Skill description/name；Prompt 变量只读显示正文解析结果；保留 MCP JSON/表单切换和常见导入格式验证。
- [ ] 新增固定平台详情组件：两平台显示独立设置、自动发现和手填路径、原生模型摘要和试运行结果；不显示模型中心选择、任意新增／删除、通用 command/args/env。
- [ ] 删除 `ConfigurationFields` / `forms/values` 中只对已专用模型编辑器可达的旧 models 分支；删除 `claude` 类型及旧平台通用字段只能在其所有迁移兼容访问都被处理之后。
- [ ] 明暗主题可切换；列表选择与详情切换使用短促、有意义的位移/淡入；主题转换限 500 ms；`prefers-reduced-motion` 关闭动效。
- [ ] 操作检查键盘焦点、表单关联 label、loading/error/empty/disabled、未保存变化提醒，以及 390 px / 1440 px 不溢出。

## 任务 5：简化模型连接与合并 SSE

**改动：** `models/ModelConnectionEditor.tsx`、`ModelCatalogEditor.tsx`、`ModelProbe.tsx`、`ModelCheckDialog.tsx`、`api/client.ts`、`api/models.ts`、新增 `api/events.ts` 及模型测试。

- [ ] 将 HTTP 流解析测试先写入 `frontend/tests/api-events.test.ts`：LF、CRLF、chunk 跨界、最后一个无空行 event、running 与 terminal、意外流结束、AbortSignal。
- [ ] 新建一个小型 `readEventStream(response, signal, onEvent)`，以 reader 释放锁和 abort 取消收尾；两个现存调用都迁移后删除 `client.ts` / `models.ts` 中重复循环。
- [ ] 保留三种已支持协议与单连接多模型；界面聚焦供应商、协议、地址、Key、模型获取/手填与默认模型。
- [ ] 将容量、输入类型、推理档位放在高级选项，移除用户手填 token 参数映射表单；仍保留当前端点旧版 `max_tokens` 必要兼容。
- [ ] 测试有效文本响应可通过，错误、空文本、截断与工具调用不能通过；同一模型连接测试在详情内展示响应、耗时、时间、取消和实际失败建议。
- [ ] 用现有本地凭据运行一次真实模型请求；草稿优先且不写入原生配置或自动替换已保存凭据。
- [ ] 删除未引用组件/样式和专用弹窗，确认模型目录测试与已保存检查不丢失。

## 任务 6：文档、类型、视觉验证和对抗性审查

- [ ] 修改 `AGENTS.md`，加入已批准代码准则：删除无关冗余逻辑、禁止层内重复防御与无依据兜底，保留实际外部边界。
- [ ] 修改 `docs/configuration-center.md` 和技术路线，删除 Claude/通用平台旧范围，说明两个固定平台配置、真实试运行与模型中心边界；补充验证后的限制。
- [ ] 修改 README：默认服务地址、端口改成明确的 5174/8001 开发方式，API proxy 指向 8001，写明端口占用不自动切走。
- [ ] 导出 `backend/openapi.json` 并再生 `frontend/src/api/schema.d.ts`；运行 `git diff --check` 并核对没有 doc 数据、密钥、本机路径进入 Git 变更。
- [ ] 执行 `uv run --locked --project backend pytest backend/tests -q` 和 `uv run --locked --project backend ruff check backend/src backend/tests`。
- [ ] 执行 `pnpm --dir frontend test`、`pnpm --dir frontend typecheck`、`pnpm --dir frontend format:check`、`pnpm --dir frontend build`。
- [ ] 使用当前本机服务在浏览器一次性检查桌面与手机、浅深两主题；跑 `impeccable detect --json` 一次，集中处理机械问题。
- [ ] 对抗性检查路径越界、手动坏路径、平台模型读写误混、旧资源冲突、密钥泄漏、并发 revision 冲突、请求 abort、timeout 和退出码伪成功；只根据证据宣称通过。
- [ ] 标记本计划每项完成，交付真实测试版本与仍受限功能。

## 计划自审

- 已批准设计的界面、资源操作、独立模型中心、固定平台、路径探测与手动输入、真实试运行、数据保留、文档同步、视觉检查和对抗性审查均有落点。
- 没有计划新增画布、Agent 调度、云端数据库、全局配置编辑或额外平台。
- 平台路径、Codex App Server、Harness headless 选项和运行时事件将先用本机生成 schema、当前版本帮助与隔离测试 fixture 逐项实证；不支持时如实呈现，不虚构兼容性。

## 实施结果

- 后端全量测试：119 项通过；Ruff 通过。
- 前端测试：14 项通过；TypeScript、Prettier、生产构建通过。
- 本机 Codex 0.171.0-alpha.13.2：App Server 只读试运行通过，模型为 `ylscode / gpt-6.1-sol`，Responses 协议。
- 本机 DeepSeek Harness 0.2.1-rc.5：程序、版本与 headless 模型摘要可读；试运行因 headless profile 缺少 API Key 以 auth 失败，界面会明确区分桌面登录和 API 凭据。
- 浏览器验收已检查桌面、390px 窄屏、浅色／深色主题、平台保存和 Codex 试运行结果。
