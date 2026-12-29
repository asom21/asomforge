# ADR 0005：以 Claude Code / Codex CLI 为执行内核的控制平面

<!-- 记录放弃自研 Agent 内核、改为封装 Claude Code 与 Codex CLI 的架构决策。 -->

- 状态：已采纳并完成后端与前端迁移
- 日期：2026-12-09
- 影响范围：执行模块、平台适配器、工作区、配置中心资源类型、后端目录结构
- 取代：[ADR 0002](./0002-v1-execution-runtime.md)、[ADR 0003](./0003-deep-agents-runtime.md)
- 2026-12-28 修订：Claude Code 侧改为直接驱动本机 CLI 的 stream-json 控制协议，不再依赖 claude-agent-sdk，见 [ADR 0007](./0007-local-claude-code-cli.md)。

## 背景

第一版由 AsomForge 自己使用 LangGraph / Deep Agents 实现节点内 Agent 循环，并维护模型连接、MCP 客户端、Skill 注入和上下文压缩。平台定位是流程编排，这部分与 Claude Code、Codex 已提供的执行能力重复，且难以跟上两家 CLI 的本地会话、权限审批和 Skill 机制。

Paperclip 的实现验证了另一条路径：控制平面只负责启动 CLI、转发事件、保存会话和结果；Agent 循环、工具调用、上下文和 Skill 加载都由 CLI 自己完成。

## 决策

- 执行内核改为 Claude Code 与 Codex CLI，平台不再实现 Agent 循环、工具循环、上下文压缩和 Skill 运行时。
- 两个平台分别使用长连接会话协议：
  - Claude Code：Claude Agent SDK（Python），通过 `canUseTool` 接收提问和权限请求；
  - Codex：`codex app-server` 的 stdio JSON-RPC，通过 `requestUserInput` 和审批请求接收运行时输入。
- `ask_user` 不再由平台提供工具，而是把 CLI 原生提问持久化为 RuntimeRequest，展示后把回答回传给同一个存活会话。
- 节点配置增加权限模式：审批或全自动；全自动仍限制在运行工作区内。
- 一个 Workflow 绑定一个工作区（Project）；每次 Run 创建一个 git worktree，节点共享。非 git 项目退回共享目录并串行写入。
- 删除全局大模型资源、模型连接、凭证管理和 `model_http`；平台适配器声明支持的模型，节点只保存模型 ID，认证由 CLI 自己管理。
- Skill 保持为资源，按平台原生机制渐进加载；只物化当前节点绑定的 Skill，不把全文拼进提示词。
- MCP 与 Tool 顶层资源删除；未来需要能力包时通过 Plugin/Capability 端口接入，当前只保留数据模型和物化接口。
- 恢复依赖 CLI 原生会话：Attempt 保存 Claude session id / Codex thread id。AsomForge 停止时结束 CLI 进程并把 Run 标记为 interrupted；重启后由用户手动恢复，不自动继续执行。进程死亡后的中间回合不承诺精确断点，也不自动重放工具。
- 观测从 LangChain 回调改为适配器事件：事件写入 SQLite，按需转发 Langfuse；Langfuse 部署保留。

## 目录结构

后端位于 `server/src/asomforge/`，与 `ui/` 应用根平级（目录决策见 [ADR 0006](./0006-server-ui-app-roots.md)）：

```text
server/                      # Python 应用根
├── pyproject.toml  uv.lock  openapi.json
├── src/asomforge/
│   ├── main.py              # 组合根：组装注入
│   ├── __main__.py
│   ├── export_openapi.py
│   ├── server/routes/       # HTTP/SSE 输入输出
│   ├── adapters/            # Claude、Codex 与进程、平台探测
│   │   ├── claude/
│   │   └── codex/
│   ├── runner/              # Run/NodeRun/Attempt、会话、工作区、事件、产物
│   ├── configuration/       # Skill、Prompt、平台资源与检查
│   ├── workflow/            # 画布定义与校验
│   └── infrastructure/      # 文件与平台设置存储
└── tests/                   # 单元与集成测试
ui/                          # TypeScript 前端应用根
```

`api/`、`execution/`、`runtimes/` 已分别改为 `server/routes/`、`runner/`、`adapters/`；旧执行内核与模型/MCP 模块已删除，不保留兼容层。

## 后果

- 正面：执行能力与 CLI 同步；删除大量自研运行时依赖；会话、权限、Skill 使用平台原生机制。
- 代价：需要处理两个平台不同的会话协议和事件模型；提问、审批、恢复能力受各 CLI 版本约束；全自动模式必须配合工作区隔离。
- 数据：旧 models、MCP、Tool 配置与引用直接失效，不做迁移；Workflow 引用缺失资源时校验报错。
- 外部契约：HTTP 接口会随节点配置和执行会话变化；前端配置中心需删除模型/MCP 页面，增加工作区与权限设置。

## 备选方案

- 继续维护自研 LangGraph/Deep Agents 内核：控制力最高，但与平台定位冲突，且持续追赶两家 CLI 的会话与 Skill 能力。
- 只做一次性 CLI 调用：实现最简单，但无法支持 Paperclip 式的中途提问、审批和会话恢复。
- 引入 Paperclip 的 runnerd、PRP 和 Rust 侧车：适合分布式多执行环境，对个人本地应用过重。
