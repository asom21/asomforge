# 把 AsomForge MCP 配置转换为 LangChain MCP 工具。
# @author tianjun
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient


def _connection_for(item: dict) -> dict[str, Any]:
    """把单个 MCP 资源转换为适配器连接配置。"""
    config = item["config"]
    transport = config.get("type", "stdio")
    if transport == "stdio":
        connection: dict[str, Any] = {
            "transport": "stdio",
            "command": config.get("command", ""),
            "args": list(config.get("args", [])),
        }
        if config.get("env"):
            connection["env"] = dict(config["env"])
        if config.get("cwd"):
            connection["cwd"] = config["cwd"]
        return connection
    if transport == "sse":
        return {
            "transport": "sse",
            "url": config.get("url", ""),
            "headers": dict(config.get("headers", {})),
        }
    return {
        "transport": "streamable_http",
        "url": config.get("url", ""),
        "headers": dict(config.get("headers", {})),
    }


async def load_mcp_tools(configs: list[dict]) -> list[BaseTool]:
    """加载节点绑定的全部 MCP 工具。"""
    if not configs:
        return []
    connections = {}
    for index, item in enumerate(configs):
        name = str(item.get("name") or item.get("id") or f"mcp-{index + 1}")
        if name in connections:
            name = f"{name}-{index + 1}"
        connections[name] = _connection_for(item)
    client = MultiServerMCPClient(
        connections,
        tool_name_prefix=True,
        handle_tool_errors=True,
    )
    return list(await client.get_tools())
