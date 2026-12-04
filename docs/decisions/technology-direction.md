# 技术路线

<!-- 记录已采用的技术方案、选择理由及后续待定事项。 -->

## 当前落地

配置中心采用 TypeScript 前端、Python 后端和本地文件。单个后端进程提供 API、按需连接检查与生产静态页面；配置中心不引入数据库、用户体系、任务队列或执行编排框架。后端按 `configuration` 上下文组织，`api`、`infrastructure`、`runtimes` 分别作为入站、存储与运行时适配器，由 `main.py` 组装注入。第一版执行链路另行使用 SQLite 运行记录和节点内 LangGraph，见下文。

| 部分 | 已采用 | 说明 |
| --- | --- | --- |
| 界面 | React、TypeScript、Vite | 直接编写类型表单；没有动态表单引擎和大型 UI 框架 |
| 后端 | Python 3.12+、FastAPI、Pydantic | 边界结构校验与 HTTP/SSE 接口 |
| 存储 | JSON、Skill 目录、私密文件 | 普通资源按 ID 保存；Skill 保留标准包名和相对资料路径 |
| 连接 | MCP 官方 Python SDK、HTTPX | stdio、Streamable HTTP、SSE；模型目录发现与明确触发的文本生成测试 |
| 平台 | Codex、DeepSeek Harness 专属适配器 | 自动发现、原生模型摘要和隔离试运行 |
| 工具链 | pnpm、uv、Prettier、Ruff、pytest | 两端依赖由锁文件固定 |
| 接口类型 | OpenAPI、openapi-typescript | 从后端结构生成前端资源与请求类型 |
| 观测 | 自托管 Langfuse、LangChain 回调 | 只经 SSH 隧道访问；凭据脱敏；观测失败不影响执行 |

本次环境验证使用 Node.js 26.1.0、pnpm 10.23.0、CPython 3.12.13。当前锁定 React 19.3.1、Vite 7.3.8、TypeScript 5.9.3、FastAPI 0.129.2、Pydantic 2.14.4、MCP SDK 1.30.0、HTTPX 0.28.1、Deep Agents 0.7.44 和 Langfuse 4.93.0；完整依赖以 frontend/pnpm-lock.yaml 和 backend/uv.lock 为准。

文件数据默认位于 doc/；docs/ 保存说明文档。配置可被未来多个 Agent 节点引用，平台配置不承载某条链路的占用状态或运行进度。同一数据根目录只允许一个后端实例协调写入，当前不做跨进程或跨机器同步。

## 选择理由与边界

当前要解决的是个人本机的配置管理，文件保存已能满足按类型、名称查找和编辑的需求。先采用直接文件读写与必要的原子替换，不增加 ORM、迁移和数据库运维。凭据通过引用与普通配置分开，当前没有系统凭据库或加密能力。

检查与执行分别验收。模型列表能读取，不代表生成可用；MCP 能握手，不代表业务工具可用；CLI 已认证，不代表 Agent 已成功运行。DeepSeek Harness 当前只能明确确认程序和版本，不能假定其认证查询接口。

实现参考 MCP、Agent Skills 规范及各平台公开接口。CC Switch 用于参考分类、导入和适配器职责，不移植其数据库、代理和客户端全局配置同步。具体依据见[配置中心设计](../superpowers/specs/2026-11-22-configuration-center-design.md)。

模型连接采用一份地址/协议/凭据管理多个模型，每模型声明容量、输入类型和推理档位。管理方式参考 DeepSeek Harness 的模型目录编辑和能力声明，但不引入其整个运行时或内置提供商目录。HTTPX 分别适配 OpenAI Chat Completions、Responses、Anthropic Messages；本地草稿测试临时显示，已保存测试按模型与 revision 登记。能力声明不是已验证能力，Anthropic 思考参数暂不接入通用档位映射。详见[多模型连接设计](../superpowers/specs/2026-11-25-model-connections-design.md)。

检查结果使用 Pydantic 领域模型贯穿调用链：适配器返回 CheckOutcome，用例层补齐资源元数据形成 CheckResult，MCP 与模型详情各有具体类型；固定平台保留 PlatformTestResult。进行中和最终 SSE 事件在输出边界校验并序列化，OpenAPI 提供事件联合类型供前端生成。内部契约或持久化错误返回脱敏 internal_error 终态，不登记成配置检查结果，取消独立处理。不增加全局 HTTP 响应包装，不保留旧检查结果兼容或自动迁移；不符合新模型的本地记录读取报错且保留原文件。详见[结果类型化设计](../superpowers/specs/2026-11-30-typed-check-results-design.md)。

后端结构采用模块优先：`configuration/` 承载配置中心模块，内部按 `resources/`、`checks/`、`models/`、`platforms/`、`imports/` 分文件夹，每个主题把契约（`contracts.py`）与用例（`service.py`）分开；`workflow/` 管理画布定义，`execution/` 管理 Run/NodeRun/Attempt、SQLite 和事件，`runtimes/agent/` 执行节点内 Agent；`api/`、`infrastructure/`、`runtimes/` 作为入站、存储和运行时适配器。`main.py` 负责组装注入；单文件模块不强行建目录，新增模块沿用同一模式。旧单模型字段、旧平台资源条目和旧检查详情的兼容读取已移除，严格读取校验保留。运行平台保留 Codex 与 DeepSeek Harness 固定设置入口，不作为配置资源类型。决策记录见 [ADR 0001](./0001-module-first-backend.md) 和 [ADR 0002](./0002-v1-execution-runtime.md)。

## 第一版执行链路（已实现基础闭环）

第一版不接入 Codex / DeepSeek Harness，由 AsomForge 自己执行 Agent：

- 画布使用 React Flow；Workflow 保存为本地 JSON 文件。
- 后端使用自研线性调度器推进节点；节点内部使用 LangChain Deep Agents 的 `create_deep_agent` 负责工具循环、Skill 渐进加载、上下文压缩和结构化输出，`ask_user` 暂停仍由平台工具触发。
- 默认 general-purpose 子 Agent 关闭；节点内不自主分派，Skill 以只读 `/skills/` 虚拟目录按需读取。
- Agent 内部能力优先使用 LangChain / Deep Agents 自带实现，自研代码只保留平台适配；新代码参考官方简洁风格。
- 运行记录使用 SQLite（`doc/runs/runs.sqlite3`），LangGraph checkpointer 单独存放；不引入 MySQL 或其他线上数据库。
- 模型协议支持 OpenAI Chat Completions、OpenAI Responses 和 Anthropic Messages；MCP 工具通过 `MultiServerMCPClient` 加载，由模型自行决定调用，不做逐次审批。
- Run 启动时读取最新 Workflow 与资源，只记录资源 ID + revision，不保存配置快照；旧 Run 不保证完整还原。
- 不设并发上限、不排队；等待回答的 Run 暂停且不占执行资源，没有超时。
- 第一版不做条件分支、循环、并行汇合、定时调度、自动崩溃恢复、A2A 和长期记忆。
- 观测采用自托管 Langfuse：节点尝试附加 LangChain 回调，会话按 Run 聚合；凭据在 SDK 侧脱敏；未配置或不可用时静默跳过，不影响执行。

详见[第一版执行链路设计](../superpowers/specs/2026-12-01-v1-execution-design.md)、[ADR 0002](./0002-v1-execution-runtime.md)、[ADR 0003](./0003-deep-agents-runtime.md) 和 [ADR 0004](./0004-self-hosted-langfuse-observability.md)。

## 后续再定

A2A 版本、外部 Agent、条件分支与并行汇合、定时调度、自动恢复、运行数据版本历史和云端数据库需求仍待讨论。当前不引入 CrewAI、MySQL 或常驻 worker，也不为未来兼容预建多套存储实现。

后续引入依赖时核对公开文档、资源开销和可验证能力。不能因为采用某个框架而改变已确认的业务流程；功能分阶段交付，每阶段独立验证和收尾。
