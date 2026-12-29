# Claude Code 本地 CLI 适配器实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 移除 `claude-agent-sdk` 依赖，把 Claude Code 适配器改为检测本机安装的 Claude Code CLI 并直接驱动它的 stream-json 控制协议。

**Architecture:** `adapters/claude/` 下新增两个文件：`protocol.py`（命令构建、消息解析、控制消息与最小 MCP JSON-RPC 应答的纯函数）与 `client.py`（`ClaudeCliSession`：子进程、握手、读写循环、控制请求分发）；`session.py` 与 `smoke.py` 改用它们；`detect.py` 改为只定位本机安装（Windows/POSIX 两套规则，无内置回退）。对外契约（`AgentRunner`、`NodeContext`、`AgentRunResult`、检测/试运行结果结构）不变。

**Tech Stack:** Python 3.12、asyncio 子进程、stream-json 行分隔 JSON、pytest（含 `psutil`，已在 dev 依赖中）。

**Spec:** `docs/superpowers/specs/2026-12-28-claude-local-cli-design.md`（执行前先读）

## Global Constraints

- 不引入任何新的第三方依赖（不得引入 `mcp`、其他 Claude SDK 或 HTTP 客户端）；`handoff` 的 JSON-RPC 响应手写。
- 不 vendor `claude_agent_sdk` 源码；最终 `server/src` 与 `server/tests` 不得再出现 `claude_agent_sdk` / `claude-agent-sdk` 字样。
- 不做多版本协议兼容层；失败时透传 CLI 的原始报错（stderr 尾部）。
- 不传 `--session-id`；新会话 ID 由 CLI 生成，从 `assistant`/`result` 帧的 `session_id` 捕获并汇报。
- 试运行固定携带空 `--system-prompt=`、`--max-turns=1`、`--permission-mode=bypassPermissions`、`--setting-sources=`。
- 定位规则无内置回退：Windows（手填 → PATH 原生 `claude.exe` → PATH 中 `claude.cmd` 垫片所在目录的 `node_modules/@anthropic-ai/claude-code/bin/claude.exe` → `~/.local/bin/claude.exe`，拒绝 `.cmd/.bat/.ps1`）；POSIX（手填 → PATH `claude` → `~/.local/bin/claude`、`~/.npm-global/bin/claude`、`~/node_modules/.bin/claude`、`~/.yarn/bin/claude`）。
- 遵循 AGENTS.md：后端文件头两行（一句话职责 + `# @author tianjun`）；类与函数中文 docstring（1–2 句）；测试函数不加 docstring；行宽 100；用 Ruff 格式化。
- **不执行 git commit**：仓库工作树有用户未提交的改动且用户未要求提交；每步的"验收"用测试命令与 `git diff --stat` 代替。不要修改与任务无关的文件。
- 测试命令统一在仓库根执行：`uv run --project server pytest <路径> -q`；静态检查：`uv run --project server ruff check server/src server/tests`、`uv run --project server ruff format --check server/src server/tests`。
- 既有未提交代码即当前代码：不要回退或覆盖工作树里与本任务无关的已有改动。

## Review Focus

以下失败模式 spec 隐含但容易漏，已在对应任务写测试：

1. 单行输出超过 asyncio 默认 64KB（大工具结果）→ `ClaudeCliSession` 启动时 `limit=8 * 1024 * 1024`，否则误判失败（Task 4）。
2. 子进程未返回 `result` 就退出（崩溃/未登录/参数错误）→ 必须返回 `failed` 且错误含 stderr 尾部，不能当 `completed`（Task 4、Task 6）。
3. 取消运行 → runner 任务被取消时 CLI 子进程树必须被杀掉，不留残留进程（Task 4）。
4. 控制请求处理抛异常或收到未知子类型 → 必须回 `control_response` error，不能让 CLI 挂起（Task 5）。
5. 一个回合内多条控制请求（如权限后接 handoff）→ 逐条应答互不阻塞，每条响应带自己的 `request_id`（Task 5）。

---

### Task 1: protocol.py —— 命令构建与常量

**Files:**
- Create: `server/src/asomforge/adapters/claude/protocol.py`
- Test: `server/tests/unit/test_claude_protocol.py`

**Interfaces:**
- Consumes: 无（新模块）
- Produces（后续任务都依赖）：
  - 常量 `MCP_SERVER_NAME = "asomforge"`、`HANDOFF_TOOL_NAME = "handoff"`、`HANDOFF_TOOL_DESCRIPTION = "向下游节点提出一次交接；可多次调用，同一目标以最后一次为准。"`、`HANDOFF_SCHEMA: dict`（与现 `session.py` 的 `HANDOFF_SCHEMA` 相同：`target`、`summary` 必填，`inputs` 可选数组）。
  - `@dataclass(frozen=True) class CliOptions`，字段与默认值：`model: str = ""`、`append_system_prompt: str = ""`、`blank_system_prompt: bool = False`、`permission_mode: str = "default"`、`permission_callback: bool = False`、`resume: str = ""`、`skills: tuple[str, ...] | None = None`、`setting_sources: tuple[str, ...] | None = None`、`allowed_tools: tuple[str, ...] = ()`、`mcp_handoff: bool = False`、`max_turns: int | None = None`
  - `def build_command(cli_path: str, options: CliOptions) -> list[str]`

- [ ] **Step 1: 写失败测试**

在 `server/tests/unit/test_claude_protocol.py`（文件头两行注释 + `# @author tianjun`）：

```python
from asomforge.adapters.claude.protocol import (
    HANDOFF_SCHEMA,
    HANDOFF_TOOL_DESCRIPTION,
    HANDOFF_TOOL_NAME,
    MCP_SERVER_NAME,
    CliOptions,
    build_command,
)


def test_build_command_session_options():
    options = CliOptions(
        model="opus",
        append_system_prompt="-你是节点提示",
        permission_mode="default",
        permission_callback=True,
        resume="sid-1",
        skills=("alpha", "beta"),
        allowed_tools=("mcp__asomforge__handoff",),
        mcp_handoff=True,
    )
    command = build_command("claude.exe", options)
    assert command[:7] == [
        "claude.exe",
        "--output-format",
        "stream-json",
        "--verbose",
        "--input-format",
        "stream-json",
        "--append-system-prompt=-你是节点提示",
    ]
    assert "--model=opus" in command
    assert "--permission-prompt-tool=stdio" in command
    assert "--permission-mode=default" in command
    assert "--resume=sid-1" in command
    assert "--allowedTools=mcp__asomforge__handoff,Skill(alpha),Skill(beta)" in command
    assert "--setting-sources=user,project" in command
    assert "--session-id" not in " ".join(command)
    index = command.index("--mcp-config")
    assert json.loads(command[index + 1]) == {
        "mcpServers": {
            "asomforge": {"type": "sdk", "name": "asomforge", "version": "1.0.0"}
        }
    }


def test_build_command_smoke_options():
    options = CliOptions(
        blank_system_prompt=True,
        permission_mode="bypassPermissions",
        setting_sources=(),
        skills=(),
        max_turns=1,
    )
    command = build_command("claude.exe", options)
    assert "--system-prompt=" in command
    assert "--max-turns=1" in command
    assert "--permission-mode=bypassPermissions" in command
    assert "--setting-sources=" in command
    assert not any(item.startswith("--append-system-prompt") for item in command)
    assert not any(item.startswith("--allowedTools") for item in command)
    assert "--mcp-config" not in command
    assert "--permission-prompt-tool=stdio" not in command


def test_build_command_without_skills_has_no_skill_rules_or_setting_sources():
    command = build_command("claude.exe", CliOptions(model="", permission_mode="default"))
    assert not any(item.startswith("--allowedTools") for item in command)
    assert not any(item.startswith("--setting-sources") for item in command)
    assert not any(item.startswith("--model") for item in command)
    assert not any(item.startswith("--resume") for item in command)


def test_mcp_constants():
    assert MCP_SERVER_NAME == "asomforge"
    assert HANDOFF_TOOL_NAME == "handoff"
    assert HANDOFF_TOOL_DESCRIPTION
    assert HANDOFF_SCHEMA["required"] == ["target", "summary"]
```

文件顶部补 `import json`。

- [ ] **Step 2: 运行确认失败**

Run: `uv run --project server pytest server/tests/unit/test_claude_protocol.py -q`
Expected: FAIL（`ModuleNotFoundError: asomforge.adapters.claude.protocol`）

- [ ] **Step 3: 实现 `protocol.py` 的命令构建部分**

- 文件头两行注释 + `# @author tianjun`；`from __future__ import annotations`、`import json`、`from dataclasses import dataclass`。
- 把现 `session.py` 的 `HANDOFF_SCHEMA` 逐字迁入，新增 `MCP_SERVER_NAME`、`HANDOFF_TOOL_NAME`、`HANDOFF_TOOL_DESCRIPTION`。
- `build_command` 输出顺序固定为：`[cli_path, "--output-format", "stream-json", "--verbose", "--input-format", "stream-json"]` → 系统提示（`blank_system_prompt` 为真加 `"--system-prompt="`，否则 `append_system_prompt` 非空加 `f"--append-system-prompt={...}"`）→ 有 `model` 加 `f"--model={...}"` → `permission_callback` 为真加 `"--permission-prompt-tool=stdio"` → 总是 `f"--permission-mode={options.permission_mode}"` → 有 `resume` 加 `f"--resume={...}"` → 工具：`allowed = list(options.allowed_tools)`，若 `options.skills is not None` 则为每个名字追加不在列表里的 `f"Skill({name})"`，非空则加 `f"--allowedTools={','.join(allowed)}"` → `max_turns is not None` 时 `f"--max-turns={options.max_turns}"` → `mcp_handoff` 时追加 `"--mcp-config"` 和 `json.dumps({"mcpServers": {MCP_SERVER_NAME: {"type": "sdk", "name": MCP_SERVER_NAME, "version": "1.0.0"}}}, ensure_ascii=False)` → 设置来源：`setting_sources = options.setting_sources`，若为 `None` 且 `options.skills is not None` 则取 `("user", "project")`，非 `None` 时加 `f"--setting-sources={','.join(setting_sources)}"`（空元组即 `"--setting-sources="`）。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/unit/test_claude_protocol.py -q`
Expected: 4 passed

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/protocol.py server/tests/unit/test_claude_protocol.py`
Expected: 无错误；`git diff --stat` 仅显示上述两个文件。

---

### Task 2: protocol.py —— 流消息解析与用户消息

**Files:**
- Modify: `server/src/asomforge/adapters/claude/protocol.py`
- Test: `server/tests/unit/test_claude_protocol.py`

**Interfaces:**
- Consumes: Task 1 的 `protocol.py`
- Produces:
  - `@dataclass(frozen=True) class ToolCall`：`id: str`、`name: str`、`input: dict`
  - `@dataclass(frozen=True) class ToolResult`：`tool_use_id: str`、`content: str`
  - `@dataclass(frozen=True) class ResultOutcome`：`is_error: bool`、`result: str`、`session_id: str`
  - `def user_message(text: str) -> dict`
  - `def frame_session_id(frame: dict) -> str`
  - `def assistant_content(frame: dict) -> tuple[list[str], list[ToolCall]]`
  - `def tool_results(frame: dict) -> list[ToolResult]`
  - `def result_outcome(frame: dict) -> ResultOutcome`

- [ ] **Step 1: 写失败测试**（追加到 `test_claude_protocol.py`）

```python
def test_user_message_shape():
    assert user_message("你好") == {
        "type": "user",
        "session_id": "",
        "message": {"role": "user", "content": "你好"},
        "parent_tool_use_id": None,
    }


def test_assistant_content_extracts_text_and_tool_use():
    frame = {
        "type": "assistant",
        "session_id": "s1",
        "message": {
            "content": [
                {"type": "text", "text": "先看看"},
                {"type": "thinking", "thinking": "内部"},
                {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}},
                {"type": "text", "text": "再继续"},
            ]
        },
    }
    texts, tools = assistant_content(frame)
    assert texts == ["先看看", "再继续"]
    assert tools == [ToolCall(id="t1", name="Bash", input={"command": "ls"})]
    assert frame_session_id(frame) == "s1"


def test_assistant_content_rejects_malformed():
    with pytest.raises(ValueError):
        assistant_content({"type": "assistant", "message": {"content": "不是列表"}})


def test_tool_results_parse_content_variants():
    frame = {
        "type": "user",
        "message": {
            "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "ok"},
                {"type": "tool_result", "tool_use_id": "t2", "content": [{"type": "text", "text": "块"}]},
                {"type": "text", "text": "旁注"},
            ]
        },
    }
    assert tool_results(frame) == [
        ToolResult(tool_use_id="t1", content="ok"),
        ToolResult(tool_use_id="t2", content="[{'type': 'text', 'text': '块'}]"),
    ]


def test_result_outcome_success_and_error():
    ok = result_outcome({"type": "result", "is_error": False, "result": "完成", "session_id": "s2"})
    assert ok == ResultOutcome(is_error=False, result="完成", session_id="s2")
    bad = result_outcome({"type": "result", "is_error": True, "result": "No conversation found", "session_id": ""})
    assert bad.is_error and bad.result == "No conversation found" and bad.session_id == ""


def test_result_outcome_tolerates_missing_fields():
    outcome = result_outcome({"type": "result"})
    assert outcome == ResultOutcome(is_error=False, result="", session_id="")
```

文件顶部补导入 Task 2 的新符号与 `pytest`。

- [ ] **Step 2: 运行确认失败**

Run: `uv run --project server pytest server/tests/unit/test_claude_protocol.py -q`
Expected: FAIL（`ImportError: cannot import name 'ToolCall'`）

- [ ] **Step 3: 实现解析函数**

- `user_message(text)` 返回上面的字典字面量。
- `frame_session_id(frame)` 返回 `str(frame.get("session_id") or "")`。
- `assistant_content(frame)`：`content = frame.get("message", {}).get("content")`；不是 `list` 时 `raise ValueError("assistant 消息格式不合法")`；遍历块（非 dict 忽略）：`type == "text"` 收集 `str(block.get("text", ""))`；`type == "tool_use"` 收集 `ToolCall(id=str(block.get("id", "")), name=str(block.get("name", "")), input=block.get("input") if isinstance(block.get("input"), dict) else {})`；其他类型忽略。返回 `(texts, tools)`。
- `tool_results(frame)`：`content` 不是 list 时返回 `[]`；遍历 `type == "tool_result"` 的块：`content = block.get("content"); content = content if isinstance(content, str) else str(content)`，`ToolResult(tool_use_id=str(block.get("tool_use_id", "")), content=content)`。
- `result_outcome(frame)`：`ResultOutcome(is_error=bool(frame.get("is_error")), result=str(frame.get("result") or ""), session_id=frame_session_id(frame))`。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/unit/test_claude_protocol.py -q`
Expected: 全部 passed

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/protocol.py server/tests/unit/test_claude_protocol.py`

---

### Task 3: protocol.py —— 控制消息与 MCP JSON-RPC 应答

**Files:**
- Modify: `server/src/asomforge/adapters/claude/protocol.py`
- Test: `server/tests/unit/test_claude_protocol.py`

**Interfaces:**
- Consumes: Task 1/2 的常量与类型
- Produces:
  - `def initialize_request(request_id: str, skills: tuple[str, ...] | None) -> dict`
  - `def control_success(request_id: str, response: dict) -> dict`
  - `def control_error(request_id: str, error: str) -> dict`
  - `def permission_allow(updated_input: dict, updated_permissions: list[dict] | None = None) -> dict`
  - `def permission_deny(message: str) -> dict`
  - `async def handle_mcp_message(server_name: str, message: dict, handoff: HandoffCall | None) -> dict | None`，其中 `HandoffCall = Callable[[dict], Awaitable[tuple[str, bool]]]`（参数为 `tools/call` 的 `arguments`，返回 `(文本, 是否错误)`）。返回值为 JSON-RPC 响应字典；通知返回 `None`（调用方负责回 ack）。

- [ ] **Step 1: 写失败测试**（追加）

```python
async def test_initialize_request_includes_skills_only_when_list():
    with_skills = initialize_request("req-1", ("alpha",))
    assert with_skills == {
        "type": "control_request",
        "request_id": "req-1",
        "request": {"subtype": "initialize", "hooks": None, "skills": ["alpha"]},
    }
    without = initialize_request("req-2", None)
    assert without["request"] == {"subtype": "initialize", "hooks": None}


def test_control_and_permission_payloads():
    assert control_success("r1", {"behavior": "allow"}) == {
        "type": "control_response",
        "response": {"subtype": "success", "request_id": "r1", "response": {"behavior": "allow"}},
    }
    assert control_error("r1", "坏了") == {
        "type": "control_response",
        "response": {"subtype": "error", "request_id": "r1", "error": "坏了"},
    }
    assert permission_allow({"command": "ls"}) == {"behavior": "allow", "updatedInput": {"command": "ls"}}
    suggestions = [{"type": "addRules", "rules": [], "behavior": "allow", "destination": "session"}]
    assert permission_allow({"command": "ls"}, suggestions) == {
        "behavior": "allow",
        "updatedInput": {"command": "ls"},
        "updatedPermissions": suggestions,
    }
    assert permission_deny("拒绝") == {"behavior": "deny", "message": "拒绝"}


async def test_mcp_message_initialize_list_and_call():
    async def handoff(args: dict):
        return f"已交接给 {args.get('target')}", False

    init = await handle_mcp_message(
        "asomforge",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}},
        },
        handoff,
    )
    assert init == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "asomforge", "version": "1.0.0"},
        },
    }
    assert await handle_mcp_message("asomforge", {"jsonrpc": "2.0", "method": "notifications/initialized"}, handoff) is None
    listed = await handle_mcp_message("asomforge", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, handoff)
    assert listed["result"]["tools"] == [
        {"name": "handoff", "description": HANDOFF_TOOL_DESCRIPTION, "inputSchema": HANDOFF_SCHEMA}
    ]
    called = await handle_mcp_message(
        "asomforge",
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "handoff", "arguments": {"target": "b"}}},
        handoff,
    )
    assert called == {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {"content": [{"type": "text", "text": "已交接给 b"}], "isError": False},
    }


async def test_mcp_message_errors():
    async def failing(args: dict):
        return "目标不存在", True

    failed = await handle_mcp_message(
        "asomforge",
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "handoff", "arguments": {}}},
        failing,
    )
    assert failed["result"]["isError"] is True
    unknown_tool = await handle_mcp_message(
        "asomforge",
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "other", "arguments": {}}},
        failing,
    )
    assert unknown_tool["error"]["code"] == -32602
    unknown_method = await handle_mcp_message("asomforge", {"jsonrpc": "2.0", "id": 6, "method": "prompts/list"}, failing)
    assert unknown_method["error"]["code"] == -32601
    unknown_server = await handle_mcp_message("nope", {"jsonrpc": "2.0", "id": 7, "method": "tools/list"}, failing)
    assert unknown_server["error"]["code"] == -32601
    no_handoff = await handle_mcp_message(
        "asomforge",
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "handoff", "arguments": {}}},
        None,
    )
    assert no_handoff["result"]["isError"] is True
```

文件顶部补导入：`initialize_request`、`control_success`、`control_error`、`permission_allow`、`permission_deny`、`handle_mcp_message`。

- [ ] **Step 2: 运行确认失败**

Run: `uv run --project server pytest server/tests/unit/test_claude_protocol.py -q`
Expected: FAIL（导入错误）

- [ ] **Step 3: 实现**

- `initialize_request(request_id, skills)`：`request = {"subtype": "initialize", "hooks": None}`；`skills is not None` 时 `request["skills"] = list(skills)`；返回 `{"type": "control_request", "request_id": request_id, "request": request}`。
- `control_success` / `control_error` 按测试形状；`permission_allow(updated_input, updated_permissions=None)` 返回 `{"behavior": "allow", "updatedInput": updated_input}`，非 `None` 时加 `"updatedPermissions"`；`permission_deny(message)` 返回 `{"behavior": "deny", "message": message}`。
- `handle_mcp_message(server_name, message, handoff)`：
  - `server_name != MCP_SERVER_NAME` → 返回 `{"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32601, "message": f"Server '{server_name}' not found"}}`；
  - `method = message.get("method")`；`msg_id = message.get("id")`；无 `method` → `None`；
  - `method == "initialize"` → result：`{"protocolVersion": (params.get("protocolVersion") or "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": MCP_SERVER_NAME, "version": "1.0.0"}}`（`params = message.get("params") or {}`）；
  - `method == "ping"` → result `{}`；
  - `method == "tools/list"` → result `{"tools": [{"name": HANDOFF_TOOL_NAME, "description": HANDOFF_TOOL_DESCRIPTION, "inputSchema": HANDOFF_SCHEMA}]}`；
  - `method == "tools/call"`：`params = message.get("params") or {}`；`name != HANDOFF_TOOL_NAME` → JSON-RPC error `-32602`（message `f"Unknown tool: {name}"`）；`handoff is None` → result `{"content": [{"type": "text", "text": "当前节点无需交接"}], "isError": True}`；否则 `text, is_error = await handoff(params.get("arguments") or {})` → result `{"content": [{"type": "text", "text": text}], "isError": is_error}`；
  - 其他 `method.startswith("notifications/")` 且无 `id` → `None`；
  - 其他带 `id` 的方法 → JSON-RPC error `-32601`（`f"Method not found: {method}"`）；其余返回 `None`。
  - 请求类响应统一 `{"jsonrpc": "2.0", "id": msg_id, "result": ...}`。`HandoffCall` 类型别名与 `Awaitable`/`Callable` 导入写在模块顶部。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/unit/test_claude_protocol.py -q`
Expected: 全部 passed

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/protocol.py server/tests/unit/test_claude_protocol.py`

---

### Task 4: client.py —— ClaudeCliSession 基础与 fake CLI 夹具

**Files:**
- Create: `server/src/asomforge/adapters/claude/client.py`
- Create: `server/tests/fixtures/fake_claude.py`
- Test: `server/tests/integration/test_claude_cli.py`

**Interfaces:**
- Consumes: Task 1–3 的 `protocol.py`；`asomforge.adapters.processes.terminate`
- Produces:
  - `PermissionHandler = Callable[[str, dict, list], Awaitable[dict]]`（参数：`tool_name`、`input`、`permission_suggestions`；返回可直接作为 `control_response.response.response` 的行为字典）
  - `HandoffCall = Callable[[dict], Awaitable[tuple[str, bool]]]`
  - `class ClaudeCliSession`：
    - `__init__(self, cli_path: str, cwd: str, options: CliOptions, permission_handler: PermissionHandler | None = None, handoff: HandoffCall | None = None, env: dict[str, str] | None = None, initialize_timeout: float = 60.0)`
    - `async def start(self) -> None`：`asyncio.create_subprocess_exec(*build_command(cli_path, options), cwd=cwd, env=..., stdin=stdin, stdout=PIPE, stderr=PIPE, start_new_session=os.name != "nt", limit=8 * 1024 * 1024)`；环境 = `os.environ` 去掉 `CLAUDECODE`，加 `CLAUDE_CODE_ENTRYPOINT="sdk-py"`，再叠加 `env` 参数。启动后立刻创建两个后台任务：`_reader_task` 持续读 stdout 行并分发（见 `read`），`_stderr_task` 持续读 stderr 存尾部（最多保留 40 行）。**必须用后台读任务 + 队列**：`initialize()` 要在调用方开始迭代 `read()` 之前就等到 `control_response`，若靠 `read()` 循环分发会死锁。
    - `async def initialize(self) -> dict`：发 `initialize_request(request_id, options.skills)`，等对应 `control_response`；成功返回其 `response` 字段（dict）；error 子类型抛 `RuntimeError(error)`；超时抛 `RuntimeError("Claude Code 初始化超时")`。
    - `async def send_user_message(self, text: str) -> None`：写一行 `user_message(text)`。
    - `async def read(self) -> AsyncIterator[dict]`：从内部 `asyncio.Queue` 逐帧 yield；`_reader_task` 对每行做 `json.loads`：`control_response` 解决等待中的 future、`control_request` 与 `control_cancel_request` 留给 Task 5（本任务先忽略，由 Task 5 加处理）、其他帧（assistant/user/result/system 等）入队；读到 EOF 时入队 `None` 哨兵并结束；读到非法 JSON 时记录 `RuntimeError("Claude Code 输出无法解析")` 入队哨兵，`read()` 在队列耗尽时抛出该异常；每次 `read()` 只应被单个消费者迭代（内部标志防止重复迭代可省略）。
    - `def stderr_tail(self) -> str`：返回捕获的 stderr 尾部（换行连接）。
    - `async def close(self) -> None`：幂等；关闭 stdin、取消 `_reader_task`/`_stderr_task`（及 Task 5 的 in-flight 任务）、最多等子进程 3 秒退出否则调用 `terminate(process)` 杀进程树；对终止调用做取消保护（外层被取消也必须能杀掉进程）。

- [ ] **Step 1: 创建 fake CLI 夹具**

`server/tests/fixtures/fake_claude.py`（文件头 + `# @author tianjun`）：Python 脚本，模拟 claude CLI 的行分隔 JSON 协议。用 `FAKE_CLAUDE_SCENARIO` 环境变量选场景（默认 `normal`），用 `FAKE_CLAUDE_PIDFILE` 传 PID 文件路径。行为：
- 读 stdin 首行：必须是 `{"type":"control_request","request":{"subtype":"initialize",...}}`；回 `{"type":"control_response","response":{"subtype":"success","request_id":<同 id>,"response":{"commands":[]}}}`。
- 再读用户消息（`type == "user"`），然后按场景输出（每行 `json.dumps(..., ensure_ascii=False)` 并 `flush`）：
  - `normal`：assistant（`content: [{"type":"text","text":"开始"},{"type":"tool_use","id":"tu1","name":"Bash","input":{"command":"ls"}}]`，`session_id: "sess-1"`）→ user（`content: [{"type":"tool_result","tool_use_id":"tu1","content":"工具结果"}]`）→ result（`{"subtype":"success","is_error":false,"result":"完成","session_id":"sess-1"}`）。
  - `large`：assistant 文本为 `"x" * 200000`，`session_id: "sess-l"` → result（result `"大消息完成"`）。
  - `hang`：若设置了 `FAKE_CLAUDE_PIDFILE` 则把 `os.getpid()` 写入该文件，然后 `time.sleep(120)`。
  - `crash`：向 stderr 写 `"boom: not logged in\n"` 并 flush，`sys.exit(2)`。
  - `permission`：先 assistant（tool_use `tu1`/`Bash`），再发 `control_request`（`request_id:"ctl-1"`，`request: {"subtype":"can_use_tool","tool_name":"Bash","input":{"command":"ls"},"permission_suggestions":[{"type":"addRules","rules":[],"behavior":"allow","destination":"session"}],"tool_use_id":"tu1"}`）；读 stdin 直到收到 `request_id == "ctl-1"` 的 `control_response`，把 `response.response` 以 `json.dumps(..., ensure_ascii=False)` 作为 result 文本（`session_id: "sess-1"`）输出。
  - `ask`：同上但 `tool_name: "AskUserQuestion"`、`input: {"questions":[{"question":"选哪个？","options":[{"label":"A"},{"label":"B"}],"multiSelect":false}]}`；把 `response.response.get("updatedInput", {})` 序列化为 result 文本。
  - `unsupported`：发 `control_request`（`request_id:"ctl-u"`，`request: {"subtype":"hook_callback"}`），等待 `control_response`，把整个 `response` 对象序列化（含 `subtype` 与 `error`）为 result 文本。
  - `handoff`：依次发三条 `control_request`（`request_id` `ctl-m1`/`ctl-m2`/`ctl-m3`，`request: {"subtype":"mcp_message","server_name":"asomforge","message": ...}`），message 依次为：`{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{}}}`、`{"jsonrpc":"2.0","id":2,"method":"tools/list"}`、`{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"handoff","arguments":{"target":"b","summary":"下游接手","inputs":["补充"]}}}`；每条等对应 `control_response` 后取 `response.response.mcp_response` 收集；最后 result 文本为 `json.dumps(收集到的三个 mcp_response, ensure_ascii=False)`。
  - `resume_missing`：如果 `sys.argv` 里有以 `--resume=` 开头的参数 → result（`is_error: true`，`result: "No conversation found with session ID: old"`，`session_id: "old"`）；否则 assistant（text `"新会话"`）→ result（`result: "恢复后完成"`，`session_id: "sess-new"`）。
  - `smoke_ok`：result（`result: "ASOMFORGE_RUNTIME_OK"`，`session_id: "s1"`）。
  - `smoke_error`：result（`is_error: true`，`result: "认证失败"`，`session_id: "s1"`）。
- 帮助函数：`emit(obj)`；`read_line()`（EOF 时 `sys.exit(0)`）；`wait_response(request_id)`（跳过其它行直到匹配）。

- [ ] **Step 2: 写失败测试**

`server/tests/integration/test_claude_cli.py`（文件头 + `# @author tianjun`）。公共夹具：

```python
FAKE = Path(__file__).resolve().parents[1] / "fixtures" / "fake_claude.py"


def patch_fake_cli(monkeypatch):
    from asomforge.adapters.claude import client

    real_build = client.build_command

    def fake_build(cli_path, options):
        return [sys.executable, "-u", str(FAKE), *real_build(cli_path, options)[1:]]

    monkeypatch.setattr(client, "build_command", fake_build)


async def collect(session, timeout: float = 15.0):
    async def read_all():
        return [frame async for frame in session.read()]

    return await asyncio.wait_for(read_all(), timeout)
```

本任务的测试：

```python
async def test_session_round_trip(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "normal")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions(resume=""))
    await session.start()
    try:
        response = await session.initialize()
        assert response == {"commands": []}
        await session.send_user_message("开始工作")
        frames = await collect(session)
    finally:
        await session.close()
    assert [frame["type"] for frame in frames] == ["assistant", "user", "result"]
    assert frames[2]["result"] == "完成"


async def test_session_reads_large_lines(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "large")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    assert len(frames[0]["message"]["content"][0]["text"]) == 200000


async def test_session_eof_without_result_exposes_stderr(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "crash")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
        await session.close()
        assert frames == []
        assert "boom: not logged in" in session.stderr_tail()
    finally:
        await session.close()


async def test_cancel_kills_child_process_tree(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "hang")
    pidfile = tmp_path / "pid.txt"
    monkeypatch.setenv("FAKE_CLAUDE_PIDFILE", str(pidfile))

    async def run_session():
        session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
        await session.start()
        try:
            await session.initialize()
            await session.send_user_message("hi")
            async for _ in session.read():
                pass
        finally:
            await session.close()

    task = asyncio.create_task(run_session())
    for _ in range(100):
        if pidfile.exists():
            break
        await asyncio.sleep(0.1)
    pid = int(pidfile.read_text())
    assert psutil.pid_exists(pid)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    for _ in range(100):
        if not psutil.pid_exists(pid):
            break
        await asyncio.sleep(0.1)
    assert not psutil.pid_exists(pid)
```

文件顶部导入：`asyncio`、`sys`、`Path`、`pytest`、`psutil`、`CliOptions`、`ClaudeCliSession`。

- [ ] **Step 3: 运行确认失败**

Run: `uv run --project server pytest server/tests/integration/test_claude_cli.py -q`
Expected: FAIL（`ModuleNotFoundError: asomforge.adapters.claude.client`）

- [ ] **Step 4: 实现 `client.py` 基础部分**

文件头两行注释 + `# @author tianjun`。要点：
- `_next_request_id()`：自增计数 + `uuid4().hex[:8]` 后缀（如 `f"req_{self._counter}_{uuid4().hex[:8]}"`，保证唯一即可）。
- `_write(message: dict)`：在 `asyncio.Lock` 内把 `json.dumps(message, ensure_ascii=False) + "\n"` 编码 UTF-8 写入 stdin 并 `drain()`；进程已结束/无 stdin/管道断开时抛 `RuntimeError("Claude Code 会话已关闭")`。**写入必须加锁**，并发到达的控制响应不能交错。
- `_reader_stderr()`：`async for` 读取 `process.stderr` 行，decode 后存入 `collections.deque(maxlen=40)`；忽略读取异常；`stderr_tail()` 返回 `"\n".join(self._stderr_lines)`。
- `_reader_stdout()`：`async for` 读取 `process.stdout` 行，`bytes.decode("utf-8", errors="replace").strip()`，空行跳过；`json.loads` 失败时记录 `RuntimeError("Claude Code 输出无法解析")` 并结束；`type == "control_response"`：取 `response = message.get("response") or {}`，`request_id = response.get("request_id")`，在 `self._pending` 中找到（并 pop）future：`subtype == "error"` → `set_exception(RuntimeError(response.get("error") or "控制请求失败"))`，否则 `set_result(response)`；`control_request` / `control_cancel_request` 在 Task 5 处理（本任务先忽略）；其他帧 `await self._frames.put(message)`。循环结束（EOF 或异常）后 `await self._frames.put(None)`。
- `read()`：`while True: frame = await self._frames.get(); if frame is None: break; yield frame`；结束时若 `self._read_error` 非空则 `raise self._read_error`。
- `initialize()`：`request_id = self._next_request_id()`，在 `self._pending[request_id]` 放 `loop.create_future()`，`_write(initialize_request(request_id, self.options.skills))`，`async with asyncio.timeout(self.initialize_timeout): response = await future`；`TimeoutError` 转 `RuntimeError("Claude Code 初始化超时")`；返回 `response.get("response") or {}`（`finally` 移除 `_pending` 项）。
- `start()`：先算好环境变量与 `build_command(cli_path, options)`，再 `create_subprocess_exec`，随后创建 `_reader_task = create_task(self._reader_stdout())`、`_stderr_task = create_task(self._reader_stderr())`。
- `close()`：幂等标志；关闭 stdin（捕获异常）；取消 `_reader_task`/`_stderr_task`（Task 5 再加 in-flight 任务）并等待 gather 完成（`return_exceptions=True`）；等待进程退出 `asyncio.wait_for(self.process.wait(), timeout=3)`，超时或异常则 `await asyncio.shield(terminate(self.process))`；对整体做取消保护：外层被取消时也要完成杀进程（捕获 `CancelledError` 后先收尾再抛出）。

- [ ] **Step 5: 运行确认通过**

Run: `uv run --project server pytest server/tests/integration/test_claude_cli.py -q`
Expected: 4 passed

- [ ] **Step 6: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/client.py server/tests/fixtures/fake_claude.py server/tests/integration/test_claude_cli.py`

---

### Task 5: client.py —— 控制请求分发（权限、提问、handoff MCP）

**Files:**
- Modify: `server/src/asomforge/adapters/claude/client.py`
- Test: `server/tests/integration/test_claude_cli.py`

**Interfaces:**
- Consumes: Task 3 的 `handle_mcp_message`、`control_success`、`control_error`；Task 4 的 `ClaudeCliSession`
- Produces: `ClaudeCliSession` 内部控制请求完整行为（`permission_handler`、`handoff` 参数生效）

- [ ] **Step 1: 写失败测试**（追加到 `test_claude_cli.py`）

```python
async def test_permission_handler_gets_request_and_answer_is_returned(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "permission")
    seen = []

    async def handler(tool_name, tool_input, suggestions):
        seen.append((tool_name, tool_input, suggestions))
        return permission_allow(tool_input, suggestions)

    session = ClaudeCliSession(
        str(FAKE), str(tmp_path), CliOptions(permission_callback=True), permission_handler=handler
    )
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    assert seen[0][0] == "Bash"
    assert seen[0][1] == {"command": "ls"}
    assert seen[0][2][0]["destination"] == "session"
    payload = json.loads(frames[-1]["result"])
    assert payload == {
        "behavior": "allow",
        "updatedInput": {"command": "ls"},
        "updatedPermissions": seen[0][2],
    }


async def test_permission_handler_exception_returns_error_response(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "permission")

    async def broken(tool_name, tool_input, suggestions):
        raise RuntimeError("内部错误")

    session = ClaudeCliSession(
        str(FAKE), str(tmp_path), CliOptions(permission_callback=True), permission_handler=broken
    )
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    payload = json.loads(frames[-1]["result"])
    assert payload["subtype"] == "error"
    assert "内部错误" in payload["error"]


async def test_mcp_handoff_messages_round_trip(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "handoff")
    calls = []

    async def handoff(args):
        calls.append(args)
        return "已交接", False

    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions(mcp_handoff=True), handoff=handoff)
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    responses = json.loads(frames[-1]["result"])
    assert responses[0]["result"]["serverInfo"]["name"] == "asomforge"
    assert responses[1]["result"]["tools"][0]["name"] == "handoff"
    assert responses[2]["result"] == {"content": [{"type": "text", "text": "已交接"}], "isError": False}
    assert calls == [{"target": "b", "summary": "下游接手", "inputs": ["补充"]}]


async def test_unsupported_control_subtype_gets_error_response(monkeypatch, tmp_path):
    patch_fake_cli(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "unsupported")
    session = ClaudeCliSession(str(FAKE), str(tmp_path), CliOptions())
    await session.start()
    try:
        await session.initialize()
        await session.send_user_message("hi")
        frames = await collect(session)
    finally:
        await session.close()
    payload = json.loads(frames[-1]["result"])
    assert payload["subtype"] == "error"
    assert "hook_callback" in payload["error"]
```

文件顶部补导入 `permission_allow`（以及 `json`）。

- [ ] **Step 2: 运行确认失败**

Run: `uv run --project server pytest server/tests/integration/test_claude_cli.py -q`
Expected: Task 4 的 4 个通过；Task 5 新测试 FAIL（控制请求未被应答 → fake 一直等响应 → `collect` 15 秒后 `TimeoutError`，不会永久挂起）

- [ ] **Step 3: 实现控制请求分发**

- 在 `_reader_stdout()` 中（不是 `read()`）：`control_request` → `request_id = message.get("request_id")`，`task = asyncio.create_task(self._handle_control_request(message))`，登记 `self._inflight[request_id] = task`，`task.add_done_callback(lambda _: self._inflight.pop(request_id, None))`；`control_cancel_request` → 取出 `self._inflight.pop(request_id, None)` 并 `task.cancel()`（不回响应）。
- `_handle_control_request(message)`：`request_id = message.get("request_id")`；`request = message.get("request") or {}`；`subtype = request.get("subtype")`：
  - `can_use_tool`：无 `permission_handler` 时抛 `RuntimeError("canUseTool callback is not provided")`；否则 `behavior = await self.permission_handler(str(request.get("tool_name") or ""), dict(request.get("input") or {}), list(request.get("permission_suggestions") or []))`，`response_data = behavior`。
  - `mcp_message`：`server_name = request.get("server_name")`，`mcp_message = request.get("message")`，缺失或非 dict 抛 `RuntimeError("Missing server_name or message for MCP request")`；`response = await handle_mcp_message(str(server_name), mcp_message, self.handoff)`；`response_data = {"mcp_response": response if response is not None else {"jsonrpc": "2.0", "result": {}}}`。
  - 其他子类型：抛 `RuntimeError(f"Unsupported control request subtype: {subtype}")`。
  - 成功后 `await self._write(control_success(request_id, response_data))`；`asyncio.CancelledError` 直接 `raise`（不发响应）；其他异常 `await self._write(control_error(request_id, str(error) or "控制请求处理失败"))`。
- `close()` 里取消所有 `_inflight` 任务（Task 4 已留清理逻辑则补充）。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/integration/test_claude_cli.py -q`
Expected: 8 passed

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/client.py server/tests/integration/test_claude_cli.py`

---

### Task 6: session.py —— ClaudeSessionRunner 改造

**Files:**
- Modify: `server/src/asomforge/adapters/claude/session.py`
- Test: `server/tests/integration/test_claude_cli.py`

**Interfaces:**
- Consumes: Task 1–5 的 `protocol.py`、`client.py`；`detect.locate_claude`、`detect.NOT_FOUND_MESSAGE`（Task 8 定义，Task 6 先按该名字导入；若先做本任务，先在 `detect.py` 顶部加常量 `NOT_FOUND_MESSAGE = "未找到 Claude Code；请安装 Claude Code 或手动填写 claude 可执行文件路径"`）
- Produces: `ClaudeSessionRunner`（`__init__(executable_path: str = "", default_model: str = "")`、`async def run(self, context, emit, ask) -> AgentRunResult`）实现不变；模块常量 `HANDOFF_TOOL = f"mcp__{MCP_SERVER_NAME}__{HANDOFF_TOOL_NAME}"`、`RESUME_NOTICE` 保持不变。

- [ ] **Step 1: 写失败测试**（追加到 `test_claude_cli.py`）

公共构造器（加到测试文件顶部区域）：

```python
def make_context(tmp_path, **overrides):
    node = AgentNode(id="a", name="节点", prompt="做事")
    values = dict(
        run_id="r",
        node_run_id="v",
        attempt_id="t",
        node=node,
        platform="claude_code",
        workspace_path=str(tmp_path),
        input_text="开始工作",
        system_prompt="系统提示",
        model="",
        permission_mode="full_auto",
        allow_questions=False,
    )
    values.update(overrides)
    return NodeContext(**values)


def patch_runner(monkeypatch):
    from asomforge.adapters.claude import session as session_module

    patch_fake_cli(monkeypatch)
    monkeypatch.setattr(session_module, "locate_claude", lambda path="": str(FAKE))
```

测试：

```python
async def test_runner_streams_messages_and_reports_session(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "normal")
    emitted = []
    sinks = []

    async def emit(message):
        emitted.append(message)

    async def sink(session_id):
        sinks.append(session_id)

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path, session_sink=sink), emit, None)
    assert result.status == "completed"
    assert result.final_text == "完成"
    assert result.session_id == "sess-1"
    assert sinks == ["sess-1"]
    assert [(m.role, m.content, m.tool_name) for m in emitted] == [
        ("assistant", "开始", None),
        ("assistant", "", "Bash"),
        ("tool", "工具结果", None),
    ]
    assert emitted[1].tool_calls == [{"id": "tu1", "name": "Bash", "input": {"command": "ls"}}]


async def test_runner_maps_permission_answers(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "permission")
    answers = iter(["allow", "allow_for_session", "deny"])

    async def ask(request):
        assert request.kind == "permission"
        return SessionAnswer(action=next(answers))

    runner = ClaudeSessionRunner()
    received = []
    for expected in ("allow", "allow_for_session", "deny"):
        emitted = []

        async def emit(message):
            emitted.append(message)

        result = await runner.run(
            make_context(tmp_path, permission_mode="approval"), emit, ask
        )
        assert result.status == "completed"
        payload = json.loads(result.final_text)
        received.append(payload)
        assert payload["behavior"] == ("deny" if expected == "deny" else "allow")
    assert received[0] == {"behavior": "allow", "updatedInput": {"command": "ls"}}
    assert received[1]["updatedPermissions"][0]["destination"] == "session"
    assert received[2] == {"behavior": "deny", "message": "用户拒绝了该工具调用"}


async def test_runner_answers_ask_user_question(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "ask")
    requests = []

    async def ask(request):
        requests.append(request)
        return SessionAnswer(answers=["B"])

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(
        make_context(tmp_path, permission_mode="full_auto", allow_questions=True), emit, ask
    )
    assert requests[0].kind == "question"
    assert requests[0].prompt == "选哪个？"
    assert json.loads(result.final_text)["answers"] == {"选哪个？": "B"}


async def test_runner_handoff_tool_calls_proposer(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "handoff")
    calls = []

    async def propose(target, summary, inputs):
        calls.append((target, summary, inputs))
        return "交接已记录"

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path, propose_handoff=propose), emit, None)
    assert result.status == "completed"
    assert calls == [("b", "下游接手", ["补充"])]
    responses = json.loads(result.final_text)
    assert responses[2]["result"]["content"][0]["text"] == "交接已记录"


async def test_runner_retries_new_session_when_resume_missing(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "resume_missing")
    emitted = []

    async def emit(message):
        emitted.append(message)

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path, session_id="old"), emit, None)
    assert result.status == "completed"
    assert result.final_text == "恢复后完成"
    assert result.session_id == "sess-new"
    assert any(m.role == "system" and m.content == RESUME_NOTICE for m in emitted)


async def test_runner_reports_missing_cli(monkeypatch, tmp_path):
    from asomforge.adapters.claude import session as session_module

    monkeypatch.setattr(session_module, "locate_claude", lambda path="": "")

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path), emit, None)
    assert result.status == "failed"
    assert "未找到 Claude Code" in result.error


async def test_runner_crash_without_result_fails_with_stderr(monkeypatch, tmp_path):
    patch_runner(monkeypatch)
    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "crash")

    async def emit(message):
        return None

    runner = ClaudeSessionRunner()
    result = await runner.run(make_context(tmp_path), emit, None)
    assert result.status == "failed"
    assert "boom: not logged in" in result.error
```

说明：`test_runner_retries_new_session_when_resume_missing` 断言 `RESUME_NOTICE` 由 `role == "system"` 的消息发出。文件顶部补导入 `AgentNode`（`asomforge.organization.contracts`）、`NodeContext`、`SessionAnswer`、`ClaudeSessionRunner`、`RESUME_NOTICE`。

- [ ] **Step 2: 运行确认失败**

Run: `grep -n "claude_agent_sdk" server/src/asomforge/adapters/claude/session.py`
Expected: 仍有输出（旧实现还依赖 SDK）。**本任务红灯阶段不要运行新写的 runner 测试**：旧实现会启动真实 SDK/真实 claude 并可能发起真实模型请求。

- [ ] **Step 3: 用自研客户端重写 `session.py`**

保留文件头（改为"直接驱动本机 Claude Code CLI 执行节点与对话…"）、`RESUME_NOTICE`、类与 `run` 签名。删掉全部 `claude_agent_sdk` 导入与 `@tool`/`create_sdk_mcp_server` 装饰器代码。新结构：

- 模块级：
  - `HANDOFF_TOOL = f"mcp__{MCP_SERVER_NAME}__{HANDOFF_TOOL_NAME}"`
  - `from asomforge.adapters.claude.client import ClaudeCliSession, ...`
  - `from asomforge.adapters.claude.detect import NOT_FOUND_MESSAGE, locate_claude`
  - `from asomforge.adapters.claude.protocol import CliOptions, HANDOFF_SCHEMA（不再需要，删除）, assistant_content, frame_session_id, permission_allow, permission_deny, result_outcome, tool_results`（按实际用到导入）
- `run()`：
  - `cli_path = locate_claude(self.executable_path)`；空 → 返回 `AgentRunResult(status="failed", error=NOT_FOUND_MESSAGE)`。
  - `skill_names = stage_skills(context.platform, context.workspace_path, context.skill_files)`（不变）。
  - 权限处理选择逻辑与原代码一致（approval/allow_questions → `_permission_handler` / `_approval_only` / `_question_only` / None；`permission_mode = "default" if approval or context.allow_questions else "bypassPermissions"`）。
  - `handoff = self._handoff_handler(context) if context.propose_handoff is not None else None`；`allowed = (HANDOFF_TOOL,) if handoff else ()`。
  - `def options_for(resume: str) -> CliOptions: return CliOptions(model=context.model or self.default_model, append_system_prompt=context.system_prompt, permission_mode=permission_mode, permission_callback=can_use_tool is not None, resume=resume or "", skills=tuple(skill_names), allowed_tools=allowed, mcp_handoff=handoff is not None)`
  - `result, emitted = await self._run_once(cli_path, options_for(context.session_id), context, emit, can_use_tool, handoff)`；resume 缺失逻辑不变（`if context.session_id and not emitted and _resume_missing(result)` → emit `RESUME_NOTICE` → 用 `options_for("")` 重跑）。
- `_handoff_handler(self, context)`：返回 `async def handle(args: dict) -> tuple[str, bool]`：解析 `target = str(args.get("target", "")).strip()`、`summary = str(args.get("summary", "")).strip()`、`inputs`（字符串时包成列表，逐项 `str(item).strip()` 过滤空值）；调用 `await context.propose_handoff(target, summary, inputs)`；`ValueError` → `return str(error), True`；成功 → `return message, False`。
- `_run_once(self, cli_path, options, context, emit, permission_handler, handoff)`：
  - 状态：`final_text = ""`、`session_id = context.session_id`、`reported = session_id`、`emitted = False`；`report_session(next_id)` 逻辑与原代码相同。
  - `session = ClaudeCliSession(cli_path, context.workspace_path, options, permission_handler=permission_handler, handoff=handoff)`。
  - `try: await session.start(); await session.initialize(); await session.send_user_message(context.input_text)`；`async for frame in session.read():` 按 `frame.get("type")`：
    - `assistant`：`sid = frame_session_id(frame)` 非空则更新 `session_id` 并 `await report_session(sid)`；`texts, tools = assistant_content(frame)`；`emitted = True`；对 `texts` 里 `text.strip()` 非空的项 `await emit(AgentMessage(role="assistant", content=text))` 并收集；`joined = "\n".join(parts)`，`joined` 非空时 `final_text = joined`；对每个 `ToolCall` emit `AgentMessage(role="assistant", content="", tool_name=tool.name, tool_call_id=tool.id, tool_calls=[{"id": tool.id, "name": tool.name, "input": tool.input}])`。顺序与原实现一致：先文本后工具（按文本块顺序；若块交错则保持"文本们在先、工具们在后"与原 `_emit_blocks` 相同——原实现按块顺序逐块 emit 文本/工具；这里若 tests 不区分顺序，可采用逐块顺序更忠实：即遍历原始块顺序 emit 文本与工具，再返回文本合集）。**实现时保持原语义：按内容块顺序 emit**（`assistant_content` 把文本与工具分开了，会导致所有文本先于工具；测试里 normal 场景文本在前工具在后，顺序一致）。为保持简单，`assistant_content` 的返回结构已固定（texts、tools），实现按 texts→tools emit 即可。
    - `user`：对 `tool_results(frame)` 每项 emit `AgentMessage(role="tool", content=item.content, tool_call_id=item.tool_use_id)`；`emitted = True`。
    - `result`：`outcome = result_outcome(frame)`；`outcome.session_id` 非空则更新并 `report_session`；`outcome.is_error` → 返回 `(AgentRunResult(status="failed", final_text=final_text, error=outcome.result or "Claude Code 执行失败", session_id=session_id), emitted)`；否则 `if outcome.result: final_text = outcome.result`，返回 `(AgentRunResult(status="completed", final_text=final_text, session_id=session_id), emitted)`。
    - 其他类型忽略。
  - 迭代自然结束（EOF 无 result）：`detail = session.stderr_tail().strip()`；`error = detail[:1000] if detail else "Claude Code 会话异常退出"`；返回 failed（带 `final_text`、`session_id`、`emitted`）。
  - `except asyncio.CancelledError: raise`；`except Exception as error: return (AgentRunResult(status="failed", final_text=final_text, error=str(error) or "Claude Code 会话中断", session_id=session_id), emitted)`。
  - `finally: await session.close()`。
- 权限/提问处理（返回 behavior dict）：
  - `_permission_handler(ask)`：`handoff` 工具 → `permission_allow(input_data)`；`AskUserQuestion` → `await self._ask_questions(ask, input_data)`；其他 → `await self._ask_permission(ask, tool_name, input_data, suggestions)`。
  - `_approval_only(ask)`：handoff → allow；AskUserQuestion → `permission_deny("该节点不允许向用户提问")`；其他 → `_ask_permission`。
  - `_question_only(ask)`：AskUserQuestion → `_ask_questions`；其他 → `permission_allow(input_data)`。
  - `_ask_questions(ask, input_data)`：同原逻辑构造 `SessionRequest(kind="question", ...)` 逐题提问；返回 `permission_allow({**input_data, "answers": answers})`。
  - `_ask_permission(ask, tool_name, input_data, suggestions)`：同原 prompt/options；`action = answer.action or (answer.answers[0] if answer.answers else "deny")`；`"allow"` → `permission_allow(input_data)`；`"allow_for_session"` → `permission_allow(input_data, updated_permissions=list(suggestions))`；其他 → `permission_deny("用户拒绝了该工具调用")`。
- `_resume_missing(result)` 原样保留。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/integration/test_claude_cli.py -q`
Expected: 全部 passed（15 个）

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/session.py server/tests/integration/test_claude_cli.py`

---

### Task 7: smoke.py —— 试运行改造

**Files:**
- Modify: `server/src/asomforge/adapters/claude/smoke.py`
- Test: `server/tests/integration/test_claude_cli.py`

**Interfaces:**
- Consumes: Task 1–5 的 `protocol.py`、`client.py`；`detect.locate_claude`、`detect.detect_claude`
- Produces: `async def test_claude(settings: PlatformSettings, timeout: float) -> PlatformTestResult`（签名与返回结构不变）；内部 `async def _run_smoke(cli_path: str, cwd: str, options: CliOptions) -> str` 返回 result 文本。

- [ ] **Step 1: 写失败测试**（追加到 `test_claude_cli.py`）

```python
async def test_smoke_runs_with_expected_options(monkeypatch, tmp_path):
    from asomforge.adapters.claude import client, smoke
    from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings

    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "smoke_ok")
    captured = []
    real_build = client.build_command

    def capture_build(cli_path, options):
        captured.append(options)
        return [sys.executable, "-u", str(FAKE), *real_build(cli_path, options)[1:]]

    async def available(settings):
        return PlatformDetection(platform="claude_code", available=True, authenticated=True, version="2.1.332")

    monkeypatch.setattr(client, "build_command", capture_build)
    monkeypatch.setattr(smoke, "detect_claude", available)
    monkeypatch.setattr(smoke, "locate_claude", lambda path="": str(FAKE))
    result = await smoke.test_claude(PlatformSettings(platform="claude_code"), 30)
    assert result.status == "passed"
    options = captured[0]
    assert options.blank_system_prompt is True
    assert options.max_turns == 1
    assert options.permission_mode == "bypassPermissions"
    assert options.setting_sources == ()
    assert options.mcp_handoff is False


async def test_smoke_reports_error_and_timeout(monkeypatch):
    from asomforge.adapters.claude import client, smoke
    from asomforge.configuration.platforms.contracts import PlatformDetection, PlatformSettings

    real_build = client.build_command

    def fake_build(cli_path, options):
        return [sys.executable, "-u", str(FAKE), *real_build(cli_path, options)[1:]]

    async def available(settings):
        return PlatformDetection(platform="claude_code", available=True, authenticated=True, version="2.1.332")

    monkeypatch.setattr(client, "build_command", fake_build)
    monkeypatch.setattr(smoke, "detect_claude", available)
    monkeypatch.setattr(smoke, "locate_claude", lambda path="": str(FAKE))

    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "smoke_error")
    failed = await smoke.test_claude(PlatformSettings(platform="claude_code"), 30)
    assert failed.status == "failed"
    assert failed.code == "failed"

    monkeypatch.setenv("FAKE_CLAUDE_SCENARIO", "hang")
    timed_out = await smoke.test_claude(PlatformSettings(platform="claude_code"), 1)
    assert timed_out.status == "failed"
    assert timed_out.code == "timeout"
```

说明：`smoke.py` 里 `detect_claude` 与 `locate_claude` 都是通过 `from ... import` 引入的模块全局，因此要 patch 在 `smoke` 模块上而不是 `detect` 模块上。`fake_claude.py` 的 `hang` 场景仅在设置了 `FAKE_CLAUDE_PIDFILE` 时写 PID 文件，然后 `sleep(120)`。

- [ ] **Step 2: 运行确认失败**

Run: `grep -n "claude_agent_sdk" server/src/asomforge/adapters/claude/smoke.py`
Expected: 仍有输出（旧实现还依赖 SDK）。**红灯阶段不要运行 smoke 测试**：旧实现会通过 SDK 启动真实 claude 并可能发起真实模型请求。

- [ ] **Step 3: 改写 `smoke.py`**

- 去掉 `claude_agent_sdk` 导入；文件头改为"用自研客户端在临时目录执行只读试运行"。
- `test_claude` 保留原有 detect 校验分支（not_installed / auth）、`executable = locate_claude(settings.executable_path)`，构造 `options = CliOptions(model=settings.default_model or "", blank_system_prompt=True, permission_mode="bypassPermissions", setting_sources=(), skills=(), max_turns=1)`；`with tempfile.TemporaryDirectory(prefix="asomforge-claude-test-") as cwd: async with asyncio.timeout(timeout): result = await _run_smoke(executable, cwd, options)`；异常映射（`TimeoutError` → timeout，其他 → failed）与状态/消息表保持原样。
- `_run_smoke(cli_path, cwd, options)`：`session = ClaudeCliSession(cli_path, cwd, options)`；`await session.start()`；`try:` `await session.initialize()`、`await session.send_user_message(SMOKE_PROMPT)`、`async for frame in session.read():` 遇到 `type == "result"` 用 `result_outcome(frame)`：`is_error` 抛 `RuntimeError(outcome.result or "Claude Code 试运行失败")`，否则 `return outcome.result`；循环结束没见到 result → 抛 `RuntimeError("Claude Code 试运行未返回结果")`；`finally: await session.close()`。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/integration/test_claude_cli.py -q`
Expected: 全部 passed

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/smoke.py server/tests/integration/test_claude_cli.py`

---

### Task 8: detect.py —— 本机定位规则

**Files:**
- Modify: `server/src/asomforge/adapters/claude/detect.py`
- Test: `server/tests/unit/test_claude_detect.py`

**Interfaces:**
- Consumes: 无（只用标准库与 `run_process`）
- Produces:
  - `NOT_FOUND_MESSAGE = "未找到 Claude Code；请安装 Claude Code 或手动填写 claude 可执行文件路径"`
  - `def locate_claude(executable_path: str = "") -> str`
  - `def _locate_windows(explicit: str, path_env: str, home: Path) -> str`
  - `def _locate_posix(explicit: str, path_env: str, home: Path) -> str`
  - `async def detect_claude(settings: PlatformSettings) -> PlatformDetection`（不变，仅未找到时 message 改为 `NOT_FOUND_MESSAGE`）

- [ ] **Step 1: 写失败测试**

`server/tests/unit/test_claude_detect.py`：

```python
from pathlib import Path

from asomforge.adapters.claude.detect import _locate_posix, _locate_windows


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    return path


def test_windows_prefers_explicit_native_path(tmp_path):
    exe = touch(tmp_path / "claude.exe")
    found = _locate_windows(str(exe), "", tmp_path / "home")
    assert Path(found) == exe.resolve()


def test_windows_rejects_batch_shim_as_explicit(tmp_path):
    shim = touch(tmp_path / "bin" / "claude.cmd")
    native = touch(tmp_path / "native" / "claude.exe")
    found = _locate_windows(str(shim), str(tmp_path / "native"), tmp_path / "home")
    assert Path(found) == native.resolve()
    assert _locate_windows(str(shim), "", tmp_path / "home") == ""


def test_windows_resolves_npm_shim_to_real_exe(tmp_path):
    npm = tmp_path / "npm"
    touch(npm / "claude.cmd")
    real = touch(npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
    found = _locate_windows("", str(npm), tmp_path / "home")
    assert Path(found) == real.resolve()


def test_windows_prefers_path_native_over_npm(tmp_path):
    npm = tmp_path / "npm"
    touch(npm / "claude.cmd")
    touch(npm / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
    native_dir = tmp_path / "native"
    native = touch(native_dir / "claude.exe")
    path_env = os.pathsep.join([str(npm), str(native_dir)])
    assert Path(_locate_windows("", path_env, tmp_path / "home")) == native.resolve()


def test_windows_falls_back_to_official_install_location(tmp_path):
    official = touch(tmp_path / "home" / ".local" / "bin" / "claude.exe")
    assert Path(_locate_windows("", "", tmp_path / "home")) == official.resolve()
    assert _locate_windows("", "", tmp_path / "empty-home") == ""


def test_posix_accepts_explicit_script_and_path(tmp_path):
    script = touch(tmp_path / "claude")
    assert Path(_locate_posix(str(script), "", tmp_path / "home")) == script.resolve()
    bin_dir = tmp_path / "bin"
    on_path = touch(bin_dir / "claude")
    assert Path(_locate_posix("", str(bin_dir), tmp_path / "home")) == on_path.resolve()


def test_posix_falls_back_to_known_locations(tmp_path):
    home = tmp_path / "home"
    expected = touch(home / ".local" / "bin" / "claude")
    assert Path(_locate_posix("", "", home)) == expected.resolve()
    npm_global = touch(home / ".npm-global" / "bin" / "claude")
    (home / ".local" / "bin" / "claude").unlink()
    assert Path(_locate_posix("", "", home)) == npm_global.resolve()
    assert _locate_posix("", "", tmp_path / "empty-home") == ""
```

文件头加 `import os`。

- [ ] **Step 2: 运行确认失败**

Run: `uv run --project server pytest server/tests/unit/test_claude_detect.py -q`
Expected: FAIL（`_locate_windows` 不存在）

- [ ] **Step 3: 改写 `detect.py`**

- 删除 `import claude_agent_sdk` 与 `_bundled` 相关代码。
- 定义 `NOT_FOUND_MESSAGE`（文案见 Interfaces）。
- `def _native(path: str | None, windows: bool = os.name == "nt") -> str`：空返回 ""；`windows` 且后缀在 `(".cmd", ".bat", ".ps1")` 返回 ""；`not candidate.is_file()` 返回 ""；返回 `str(candidate.resolve())`。
- `_locate_windows(explicit, path_env, home)`：按 Global Constraints 的 Windows 顺序实现；PATH 分割用 `os.pathsep`，只考虑绝对路径目录；先扫 `claude.exe`，再扫有 `claude.cmd` 的目录下的 `node_modules/@anthropic-ai/claude-code/bin/claude.exe`；最后 `home/.local/bin/claude.exe`；都没有返回 ""。
- `_locate_posix(explicit, path_env, home)`：`explicit` 用 `_native(explicit, windows=False)`；然后 `shutil.which("claude", path=path_env)`；再依次检查 `home/".local/bin/claude"`、`home/".npm-global/bin/claude"`、`home/"node_modules/.bin/claude"`、`home/".yarn/bin/claude"`（`is_file` 即返回 resolved）；都没有返回 ""。
- `locate_claude(executable_path="")`：`os.name == "nt"` 走 `_locate_windows`，否则 `_locate_posix`，参数为 `os.environ.get("PATH", "")` 与 `Path.home()`。
- `claude_models()`、`detect_claude()` 保持其余逻辑；未找到分支的 `message=NOT_FOUND_MESSAGE`；docstring 更新（不再提 Agent SDK）。

- [ ] **Step 4: 运行确认通过**

Run: `uv run --project server pytest server/tests/unit/test_claude_detect.py -q`
Expected: 全部 passed

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src/asomforge/adapters/claude/detect.py server/tests/unit/test_claude_detect.py`

---

### Task 9: 移除 `claude-agent-sdk` 依赖

**Files:**
- Modify: `server/pyproject.toml`（删除 dependencies 中的 `"claude-agent-sdk>=0.2.190",`）
- Modify: `server/uv.lock`（由 `uv lock` 生成）

**Interfaces:**
- Consumes: Task 6–8 完成后代码与测试不再 import SDK
- Produces: 依赖锁不再包含 `claude-agent-sdk`

- [ ] **Step 1: 确认无残留引用**

Run: `grep -rn "claude_agent_sdk\|claude-agent-sdk" server/src server/tests`
Expected: 无输出（除本计划/文档目录外）

- [ ] **Step 2: 改 `pyproject.toml` 并更新锁与虚拟环境**

删除 `dependencies` 里的 `"claude-agent-sdk>=0.2.190",` 一行；然后：

Run: `uv lock --project server`
Run: `uv sync --project server --locked --link-mode copy`

- [ ] **Step 3: 验证 SDK 与内置 claude.exe 已不在环境中**

Run: `uv run --project server python -c "import importlib.util; print(importlib.util.find_spec('claude_agent_sdk'))"`
Expected: 输出 `None`
Run: `ls server/.venv/Lib/site-packages/claude_agent_sdk 2>/dev/null || echo removed`
Expected: `removed`（或不存在）

- [ ] **Step 4: 跑全量后端测试**

Run: `uv run --project server pytest server/tests -q`
Expected: 全部 passed（不得有 import claude_agent_sdk 的失败）

- [ ] **Step 5: 验收（不提交）**

Run: `uv run --project server ruff check server/src server/tests`

---

### Task 10: 文档与 ADR

**Files:**
- Modify: `AGENTS.md`（第 28 行、第 44 行）
- Modify: `README.md`（第 61 行树注释、第 97 行技术方向）
- Modify: `docs/decisions/technology-direction.md`（第 9、21、22、64 行）
- Modify: `docs/architecture/project-structure.md`（`adapters/` 表格行与 claude 目录清单）
- Modify: `docs/decisions/0005-cli-agent-control-plane.md`（顶部加一行说明其"Claude 使用 Agent SDK"表述被 ADR 0007 修订）
- Create: `docs/decisions/0007-local-claude-code-cli.md`

- [ ] **Step 1: 更新既有文档**

- `AGENTS.md:28`：`Claude 使用 Agent SDK` → `Claude 直接驱动本机安装的 Claude Code CLI（stream-json 控制协议）`；`AGENTS.md:44`：`通过 Claude Agent SDK / Codex app-server 执行节点和对话回合` → `通过本机 Claude Code CLI 的 stream-json 控制协议 / Codex app-server 执行节点和对话回合`。
- `README.md:61`：`Claude Agent SDK 与 Codex app-server 适配器` → `本机 Claude Code CLI 与 Codex app-server 适配器`；`README.md:97`：`Agent 执行使用 Claude Agent SDK 和 \`codex app-server\`，平台不再维护自己的模型客户端、MCP 客户端或 Agent 循环。` → `Agent 执行直接驱动本机安装的 Claude Code CLI（stream-json 控制协议）和 \`codex app-server\`，项目依赖与分发物不包含 Claude Code 本体；平台不再维护自己的模型客户端、MCP 客户端或 Agent 循环。`
- `docs/decisions/technology-direction.md`：第 9 行改为"Claude Code 直接驱动本机安装的 Claude Code CLI（stream-json 控制协议），Codex 通过 `codex app-server` 的 stdio JSON-RPC 连接"；第 21 行执行行改为"本机 Claude Code CLI、Codex app-server"；第 22 行协作交接行补充"由自研客户端按 JSON-RPC 应答 `mcp_message`"；第 64 行"通过 Claude Agent SDK 注入进程内 MCP 工具"改为"通过 Claude Code CLI 的 stream-json 控制协议注入 MCP 工具"。
- `docs/architecture/project-structure.md`：`adapters/` 行改为"本机 Claude Code CLI、Codex app-server、进程与平台探测"；claude 目录清单改为列出 `detect.py`、`protocol.py`、`client.py`、`session.py`、`smoke.py` 各自一句话职责。
- `docs/decisions/0005-cli-agent-control-plane.md`：在状态或顶部说明处加一行："2026-12-28 修订：Claude Code 侧改为直接驱动本机 CLI 的 stream-json 控制协议，不再依赖 claude-agent-sdk，见 [ADR 0007](./0007-local-claude-code-cli.md)。"

- [ ] **Step 2: 新增 ADR 0007**

`docs/decisions/0007-local-claude-code-cli.md`（中文，与现有 ADR 风格一致，带 `<!-- 记录… -->` 注释行）：状态"已采纳"、日期 2026-12-28；背景（`claude-agent-sdk` wheel 自带 381MB `claude.exe`，`uv sync` 自动下载，定位逻辑优先用内置副本，用户要求只检测并使用本机安装的 Claude Code）；决策（移除依赖；自研 `protocol.py` + `client.py` 复刻 stream-json 控制协议；`detect.py` 只定位本机安装的 Windows/POSIX 规则，无内置回退；只面向 2.1.x）；后果（安装体积/下载显著减小；协议为 CLI 内部协议，版本变化需跟随；排查时透传 CLI 原始错误）；备选方案（保留 SDK 仅排除打包、vendor SDK 源码、`--permission-prompt-tool` 旁路——各自为何未选）。

- [ ] **Step 3: 验收（不提交）**

Run: `grep -rn "Agent SDK\|claude-agent-sdk" AGENTS.md README.md docs/decisions/technology-direction.md docs/architecture/project-structure.md`
Expected: 仅剩 ADR 0005 的修订说明与 ADR 0007 中的历史描述。

---

### Task 11: 全量验证与真机冒烟

**Files:** 无新增（只读验证）

- [ ] **Step 1: 全量后端检查**

Run: `uv run --project server pytest server/tests -q`
Run: `uv run --project server ruff check server/src server/tests`
Run: `uv run --project server ruff format --check server/src server/tests`
Expected: 全部通过（格式化若有差异，先 `ruff format` 改了再复跑）

- [ ] **Step 2: 真机定位与协议冒烟（不调用付费模型回合）**

Run:
```bash
uv run --project server python -c "from asomforge.adapters.claude.detect import locate_claude; print(locate_claude())"
```
Expected: 输出本机 npm 安装的真实路径 `C:\Users\jun.tian\AppData\Roaming\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe`（不是 site-packages 下的任何路径）。

Run:
```bash
uv run --project server python -c "import asyncio, tempfile; from asomforge.adapters.claude.detect import detect_claude; from asomforge.configuration.platforms.contracts import PlatformSettings; print(asyncio.run(detect_claude(PlatformSettings(platform='claude_code'))).model_dump())"
```
Expected: `available=True`、`version` 取自本机 claude（2.1.332）、`authenticated=True`、`executable_path` 为上面同一路径。

- [ ] **Step 3: 汇总**

向用户汇报：改动文件清单（`git diff --stat` 与新增文件）、测试数、真机检测结果；并说明需用户手动验收的项（spec 中"真机手动验证"1–6：平台页试运行、启动任务 handoff、审批/提问、恢复、取消无残留）。不提交。

---

## Self-review 记录

- **Spec 覆盖**：目标 1（移除依赖）→ Task 9；目标 2（定位规则）→ Task 8；目标 3（客户端复刻行为：消息流/权限/提问/handoff/resume/session id/skills/smoke）→ Task 1–7；目标 4（契约不变）→ Task 6/7 签名不变并有回归测试；文档与 ADR → Task 10；验收 → Task 11。
- **类型一致性**：`CliOptions` 字段、`build_command`、`protocol` 解析函数、`ClaudeCliSession` 方法、`PermissionHandler`/`HandoffCall`、`_run_once` 参数在各任务中一致。
- **Review Focus 测试落点**：1→Task 4 large；2→Task 4 crash + Task 6 crash；3→Task 4 cancel；4→Task 5 handler 异常与 unsupported；5→Task 5 顺序多条控制请求（permission 场景含一条、handoff 场景含三条顺序应答）。
