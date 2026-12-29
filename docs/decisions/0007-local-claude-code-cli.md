# ADR 0007：直接驱动本机 Claude Code CLI

<!-- 记录移除 claude-agent-sdk 依赖、改为直接驱动本机 Claude Code CLI 的决策。 -->

- 状态：已采纳
- 日期：2026-12-28
- 影响范围：Claude Code 适配器、后端依赖与锁文件、平台检测与试运行
- 修订：[ADR 0005](./0005-cli-agent-control-plane.md) 中 Claude Code 侧的接入方式

## 背景

Claude Code 适配器此前通过 `claude-agent-sdk` 驱动 Claude Code。该依赖的 wheel 自带 `claude_agent_sdk/_bundled/claude.exe`（约 381MB，即 Claude Code 本体），执行 `uv sync` 即自动下载；`detect.py` 的定位逻辑优先使用这份内置副本，本机通过 npm 全局安装的 Claude Code 反而没有被用上。

用户要求只检测本地环境并使用本机安装的 Claude Code：项目不携带、不自动下载 Claude Code 本体，安装后端只得到 Python 依赖。

## 决策

- 移除 `claude-agent-sdk` 依赖并同步 `uv.lock`；项目依赖与分发物不包含 Claude Code 本体。
- 自研 `protocol.py` + `client.py` 复刻实际用到的 stream-json 控制协议：`protocol.py` 构建 CLI 命令、解析流消息、构造控制应答并以最小 JSON-RPC 实现应答 MCP 请求；`client.py` 的 `ClaudeCliSession` 负责子进程启动与清理、握手、读写循环、控制请求分发与权限回调桥接。
- `handoff` 工具通过 `--mcp-config` 声明为 SDK MCP 服务器，由自研客户端应答 `mcp_message` 控制请求，不再依赖 SDK 的进程内 MCP 装饰器。
- `detect.py` 只定位本机安装的 Claude Code，没有任何内置回退：
  - Windows：手填路径 → PATH 中的原生 `claude.exe` → npm 全局安装（沿 `claude.cmd` 垫片解析到 `node_modules/@anthropic-ai/claude-code/bin/claude.exe`）→ 官方安装位置 `~/.local/bin/claude.exe`，拒绝 `.cmd`/`.bat`/`.ps1` 垫片；
  - POSIX：手填路径 → PATH 中的 `claude` → `~/.local/bin`、`~/.npm-global/bin`、`~/node_modules/.bin`、`~/.yarn/bin` 下的 `claude`；
  - 找不到时提示安装 Claude Code 或手动填写可执行文件路径。
- 只面向 Claude Code 2.1.x 的 stream-json 控制协议，不做多版本兼容层；检测照旧显示 `claude --version` 与认证状态，试运行和节点执行改用同一自研客户端。
- 对外契约不变：`ClaudeSessionRunner` 仍实现 `AgentRunner`，节点上下文、消息与请求回调、平台检测与试运行结果结构保持原样。

## 后果

- 正面：后端安装体积与下载量显著减小；使用用户本机安装并自行升级的 Claude Code；依赖与分发物不包含 Claude Code 本体。
- 代价：stream-json 控制协议是 CLI 的内部协议，Claude Code 版本变化时协议可能变化，需要跟随调整；平台自行维护握手、控制请求分发与 MCP 应答等实现。
- 排查：协议解析失败或会话异常退出时，节点失败信息透传 CLI 原始错误与标准错误尾部；平台检测显示版本，便于核对版本差异。
- 外部契约：HTTP 接口、运行记录结构与配置中心不变。

## 备选方案

- 保留 `claude-agent-sdk`，仅排除内置 Claude Code 的打包：wheel 本身仍携带约 381MB 的 `claude.exe`，`uv sync` 仍会下载，体积与下载问题没有解决；SDK 的定位与启动逻辑需要另行绕过，升级 SDK 时仍要回归，未采用。
- vendor SDK 源码：可以脱离依赖版本约束，但需要复制大量未用到的传输、消息类型与 MCP 代码并自行跟随上游修补，维护与许可负担都大于自研最小客户端，未采用。
- 用 `--permission-prompt-tool` 指向自建 MCP 工具承接权限审批：仍要自行驱动 stream-json 会话并通过 `mcp_message` 提供 MCP 服务器，协议工作没有减少；`AskUserQuestion` 与“本会话允许”的权限建议回传等既有行为还要另行改写，未采用。
