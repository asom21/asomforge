# 验证 MCP 配置能转换为 LangGraph 可用的工具。
# @author tianjun
import sys
from pathlib import Path

import pytest

from asomforge.runtimes.agent.mcp import load_mcp_tools


@pytest.mark.asyncio
async def test_mcp_config_loads_prefixed_tools():
    fixture = Path(__file__).parents[1] / "fixtures" / "mcp_server.py"
    tools = await load_mcp_tools(
        [
            {
                "id": "fixture-id",
                "name": "fixture",
                "config": {
                    "type": "stdio",
                    "command": sys.executable,
                    "args": [str(fixture)],
                },
            }
        ]
    )
    assert tools
    assert tools[0].name.startswith("fixture_")
