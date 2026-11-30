# 定义 DeepSeek Harness 隔离试运行使用的受限补丁。
# @author tianjun
DISABLED_PLUGINS = (
    "tool-plugin-manager",
    "tool-working-directory",
    "tool-bash",
    "tool-pwsh",
    "tool-fs",
    "tool-fs-search",
    "tool-jobs",
    "tool-skill",
    "tool-subagent",
    "tool-subagent-fork",
    "tool-subagent-control",
    "tool-subagent-list-agents",
    "tool-workflow",
    "tool-todo",
    "tool-goal",
    "tool-web",
    "tool-result-pruner",
    "mcp-resources",
    "commands",
    "plan-mode",
    "ptc-runtime",
    "workflow-ptc",
    "terminal-bash",
    "terminal-pwsh",
    "persistent-bash",
    "persistent-pwsh",
    "session-log-deepseek",
    "session-telemetry-otel",
)

SMOKE_PATCH = "- id: sandbox-policy\n  config:\n    mode: read-only\n" + "".join(
    f"- id: {plugin}\n  disabled: true\n" for plugin in DISABLED_PLUGINS
)
