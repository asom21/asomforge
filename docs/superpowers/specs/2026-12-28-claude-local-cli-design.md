# Claude Code 本地 CLI 适配器设计

<!-- 说明移除 claude-agent-sdk 依赖、直接驱动本机 Claude Code CLI 的范围、协议与验收要求。 -->

状态：待批准（2026-12-28）
范围：移除 `claude-agent-sdk` 依赖（它自带 381MB 的 Claude Code 可执行文件），把 Claude Code 适配器改为检测并直接驱动本机安装的 Claude Code CLI。桌面应用（P2）在本项之后实施。

## 背景与为什么

- `server/pyproject.toml` 依赖 `claude-agent-sdk`（0.2.190）。它的 Windows wheel 自带 `claude_agent_sdk/_bundled/claude.exe`（v2.1.337，约 381MB），`uv sync` 即自动下载 Claude Code 本体。
- `adapters/claude/detect.py` 的 `locate_claude()` 优先用这个内置 exe，本机通过 npm 全局安装的 Claude Code（2.1.332，原生 exe 在 `AppData\Roaming\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe`）反而没被用上。
- 用户要求：只检测本地环境并使用本机安装的 Claude Code；项目不携带、不自动下载 Claude Code 本体。

因此移除 SDK 依赖，适配器直接驱动本地 `claude` CLI，复刻 SDK 中我们实际使用的那部分行为。

## 目标

1. 移除 `claude-agent-sdk` 依赖和所有 import；`uv sync` 不再下载 Claude Code 二进制；`uv.lock` 同步更新。
2. `locate_claude` 只认本机安装的 Claude Code（见定位规则），没有任何内置回退。
3. 自研最小客户端复刻现有行为：流式助手消息与工具调用/结果转发、权限与提问回调、`handoff` 工具、`resume`（含会话缺失时自动新开）、原生会话 ID 汇报、Skill 注入、平台试运行。
4. 对外行为与契约不变：`ClaudeSessionRunner` 实现 `AgentRunner`，`NodeContext` / `AgentRunResult` / `emit` / `ask` 回调、平台检测与试运行结果结构保持不变。

## 非目标

- 不做多版本协议兼容层；只面向本机安装的 Claude Code 2.1.x 的 stream-json 控制协议。
- 不引入新的第三方 Claude/MCP 依赖库；`handoff` 的 SDK-MCP 通道按 JSON-RPC 最小实现。
- 不改运行引擎、配置中心契约、HTTP 接口与 Codex 适配器。
- 不做首次登录引导（沿用检测提示"请在终端完成登录"）。

## 已定决策

| 主题 | 决定 |
| --- | --- |
| 顺序 | 先本项（P1），再做桌面应用（P2）。 |
| 实现路线 | 自研最小客户端，复刻 SDK 用到的 stream-json 控制协议（方案 A）；不 vendor SDK 源码，不走旁路。 |
| 定位规则 | Windows：手动填写路径 → PATH 中的原生 `claude.exe` → npm 全局安装（沿 `claude.cmd` 垫片解析到 `node_modules/@anthropic-ai/claude-code/bin/claude.exe`）→ 官方安装器位置（`~/.local/bin/claude.exe`），拒绝 `.cmd/.bat/.ps1` 垫片。POSIX：手动填写路径 → PATH 中的 `claude`（允许脚本）→ `~/.local/bin/claude`、`~/.npm-global/bin/claude`、`~/node_modules/.bin/claude`、`~/.yarn/bin/claude`。找不到则提示安装或手填路径。 |
| 版本策略 | 面向本机 2.1.x 协议；检测照旧显示 `claude --version`；协议解析失败时把 CLI 原始输出/报错透传到节点失败信息；不做多版本兼容层。 |

## 协议事实（已核对本机 SDK 0.2.190 源码与 CLI 2.1.332）

以下为 SDK 内部实际收发的形状，作为实现参照（我们只复刻其中用到的部分）。

### 启动命令与参数

- 命令前缀：`claude.exe --output-format stream-json --verbose --input-format stream-json`，`cwd` 为工作区路径。
- 按现有选项映射（与 SDK 一致）：
  - 系统提示 `preset claude_code + append` → `--append-system-prompt <append>`；没有系统提示时（试运行）传 `--system-prompt=`（空值），与 SDK 相同，清空预设提示词和工具说明；
  - 有模型时 `--model=<model>`；
  - `--permission-mode=<default|bypassPermissions>`；
  - 提供权限/提问回调时 `--permission-prompt-tool stdio`（SDK 在 `can_use_tool` 非空时隐式设置；已实测本机 CLI 接受该隐藏参数）；
  - 恢复会话 `--resume=<session_id>`（等号形式，避免可选值被拆开）；不传 `--session-id`，新会话 ID 由 CLI 生成并从 `assistant`/`result` 消息捕获（与现在一致）；
  - `--allowedTools=<逗号连接>`：现有 `allowed_tools`（即 `mcp__asomforge__handoff`）加上 Skill 规则——`skills` 为非空列表时每个追加 `Skill(<name>)`；
  - `--setting-sources=<逗号连接>`：`skills` 为列表且未显式设置时默认 `user,project`；试运行时为空串（`--setting-sources=`）；
  - 需要 `handoff` 时 `--mcp-config` 后跟 JSON：`{"mcpServers":{"asomforge":{"type":"sdk","name":"asomforge","version":"1.0.0"}}}`；
  - 试运行（对应现 `smoke.py`）：`--system-prompt=`（空）、`--max-turns=1`、`--permission-mode=bypassPermissions`、`--setting-sources=`、`--model`（有默认模型时）、无 MCP、无 skills（已实测本机 CLI 接受 `--max-turns`）。
- 环境变量：继承进程环境并去掉 `CLAUDECODE`（避免 CLI 误认为运行在 Claude Code 父会话中）；设 `CLAUDE_CODE_ENTRYPOINT=sdk-py`（与 SDK 相同）。
- stdin/stdout 为 UTF-8 行分隔 JSON；stderr 捕获尾部（用于失败信息）。

### 握手与消息流

1. 启动后发控制请求：`{"type":"control_request","request_id":"req_<n>_<hex>","request":{"subtype":"initialize","hooks":null,"skills":[...]}}`（`skills` 为列表时带上；无则省略），等待对应的 `control_response` 成功。
2. 写用户消息：`{"type":"user","session_id":"","message":{"role":"user","content":"<input_text>"},"parent_tool_use_id":null}`。
3. 逐行读取 stdout：
   - `control_request`：异步分发并在完成后回 `control_response`；
   - `control_response`：匹配我方请求（initialize）；
   - `control_cancel_request`：取消对应处理中的控制请求（不回响应）；
   - `assistant`：`message.content` 中 `text` → 助手文本，`tool_use` → 工具调用消息（含 id/name/input），`thinking` 等忽略；顶层 `session_id` 用于汇报；
   - `user`：`tool_result` 块 → `role=tool` 消息（tool_use_id、内容）；
   - `result`：本回合结束（与 SDK `receive_response` 一致，遇到第一个 result 即停）；`is_error` → 失败（error 取 `result` 文本），否则完成、`final_text` 优先 `result.result`；顶层 `session_id` 用于汇报；
   - 其他类型（`system`、`stream_event` 等）可忽略，`system/init` 的 `session_id` 可用作兜底。
4. 结束后关闭 stdin，短暂等待进程退出，再终止（取消时直接杀进程树）。

### 控制请求处理

- `can_use_tool`（请求字段：`tool_name`、`input`、`permission_suggestions`、`tool_use_id` 等）：
  - 允许：`{"behavior":"allow","updatedInput":<原 input 或修改后的 input>}`；"本会话允许"时附 `updatedPermissions`（把 `permission_suggestions` 原样回传）。
  - 拒绝：`{"behavior":"deny","message":"..."}`。
  - 映射沿用现有规则：`handoff` 工具直接放行；`AskUserQuestion` 逐题转 `SessionRequest`，允许时 `updatedInput.answers` 按问题文本填答案；其他工具走允许 / 本会话允许 / 拒绝。无回调时回 error。
- `mcp_message`（字段 `server_name`、`message` 为 JSON-RPC）：只服务 `asomforge` 一个 SDK MCP 服务器，手写最小应答：
  - `initialize` → 返回协议版本、`capabilities.tools`、`serverInfo`；
  - `notifications/initialized` 等通知 → 无需响应时回 `{"jsonrpc":"2.0","result":{}}` 作为 ack；
  - `tools/list` → 返回 `handoff` 工具（名称 `handoff`、描述、`inputSchema` 即现有 `HANDOFF_SCHEMA`）；
  - `tools/call` → 调 `propose_handoff`，成功返回 `content:[{type:"text",text:...}]`，失败返回 `isError:true`（含原因）；
  - 未知 server / 方法 → JSON-RPC error（-32601）。
- `hook_callback` 等其他子类型：回 error（本项目不用 hooks）。

### 会话恢复与进程清理

- resume 失败判定沿用现有 `_resume_missing`（`no conversation found` / session not found 等）：已发出过助手消息则不重试；否则发系统提示并新开会话重跑。
- 取消或异常时终止子进程并清理进程树（Windows 用 `taskkill /T /F` 或等价方式），避免残留 CLI 子进程。

## 检测与试运行

- `detect.py`：`locate_claude` 按定位规则查找：Windows 上拒绝 `.cmd/.bat/.ps1` 垫片、npm 目录返回真实 `bin/claude.exe`；POSIX 上照 SDK 语义允许 PATH 或上述目录中的 `claude`（可以是脚本）。`claude --version` 与 `claude auth status` 照旧；找不到时消息改为"未找到 Claude Code；请安装 Claude Code 或手动填写 claude 可执行文件路径"。
- `smoke.py`：用同一客户端在隔离临时目录一次性运行（空 `--system-prompt=`、`bypassPermissions`、`--max-turns=1`、`--setting-sources=`、无 MCP、无 skills、可选 `--model`），从 `result` 读取结果；超时沿用 `asyncio.timeout(ASOMFORGE_CHECK_TIMEOUT)`。

## 代码结构与依赖

- `adapters/claude/detect.py`：定位与检测，去掉 `claude_agent_sdk` import 与内置回退。
- `adapters/claude/protocol.py`（新）：命令行参数构建、流消息解析、控制消息构造、MCP JSON-RPC 最小应答等纯函数，便于单测。
- `adapters/claude/client.py`（新）：`ClaudeCliSession`——子进程启动与清理、握手、读写循环、控制请求分发、权限回调桥接。
- `adapters/claude/session.py`：`ClaudeSessionRunner` 改用新客户端；`handoff` 工具由 SDK 装饰器改为 JSON 描述 + 回调；权限/提问处理产出 wire 结构。
- `adapters/claude/smoke.py`：改用新客户端。
- `server/pyproject.toml` 去掉 `claude-agent-sdk`，同步 `uv.lock`；确认全仓无残留 import。
- 文档：AGENTS.md（"Claude 使用 Agent SDK" → "直接驱动本机 Claude Code CLI 的 stream-json 控制协议"）、README、docs/decisions/technology-direction.md；新增 ADR 0007 记录"直接驱动本地 Claude Code、不依赖 claude-agent-sdk"，并注明对 ADR 0005 的修订。

## 测试与验证

自动化：

- 单元测试（新增）：
  - 参数构建：给定当前选项组合断言命令行（`--append-system-prompt`、model、permission-mode、permission-prompt-tool、`--resume=`、allowedTools、setting-sources、mcp-config、无 `--session-id`、试运行的空 `--system-prompt=` 等）。
  - 消息解析：assistant 文本/工具调用、user 工具结果、result 成功与失败、session_id 捕获。
  - 控制请求：`can_use_tool` 允许/拒绝/本会话允许；`AskUserQuestion` → answers；`mcp_message` 的 initialize、tools/list、tools/call 成功与失败、通知 ack、未知方法；未知子类型回 error。
  - 恢复缺失判定；定位规则（用临时目录/环境变量注入覆盖 Windows 与 POSIX 两套：手填、PATH、npm 布局、官方位置的组合）。
- 集成测试（fake CLI 进程）：用 Python 脚本模拟 claude CLI 的流式握手、`can_use_tool`、`mcp_message` 与用户消息读取，覆盖正常回合、权限允许/拒绝、提问、handoff 调用、resume 失败重开、取消杀进程。
- 现有检查全部通过：pytest、ruff check/format。
- `uv sync` 后确认 site-packages 不再有 `_bundled/claude.exe`，安装不再下载 Claude Code 本体。

真机手动验证：

1. 平台页检测本机 npm 安装的 Claude Code（显示 2.1.332 与已登录状态），无内置回退。
2. 试运行通过。
3. 启动一个任务：助手消息/工具调用流式显示，`handoff` 工具提交成功，验收后下游推进。
4. 审批模式：工具权限按钮允许/拒绝/本会话允许均生效；提问节点收到 AskUserQuestion 并回填答案。
5. 重启后恢复会话（resume）成功；伪造失效会话 ID 触发"自动新开会话并提示"。
6. 取消运行后无残留 `claude.exe` 进程。

## 风险与边界

- stream-json 控制协议是 CLI 的内部协议，随版本可能变化：本机固定 2.1.x；失败时透传 CLI 原始报错；检测显示版本，方便排查。
- 细节以本机 CLI 实测为准（例如 MCP 初始化握手字段、`updatedPermissions` 形状）；上面的对照来自 SDK 0.2.190 源码。
- 首次在本机未登录 Claude Code 时只能在终端登录（与 Codex 相同的前提）。

## 留给构建者的决定

- `client.py` / `protocol.py` 内部函数与数据结构的具体命名。
- 子进程读取的缓冲与超时细节（initialize 超时、退出宽限时长）。
- stderr 保留行数与失败信息格式。
- fake CLI 测试脚本的放置位置与命名。
