# 按环境变量接入 Langfuse 追踪，未配置时完全关闭。
# @author tianjun
import logging
import os
import re
from typing import Any

from asomforge.execution.contracts import NodeContext

logger = logging.getLogger(__name__)
SECRET_KEY = re.compile(
    r"^(api[_-]?key|authorization|proxy-authorization|password|secret|secret[_-]key|"
    r"access[_-]token|refresh[_-]token|cookie|set-cookie)$",
    re.IGNORECASE,
)
_client = None


def mask_secrets(data: Any) -> Any:
    """递归脱敏追踪数据中的凭据字段。"""
    if isinstance(data, dict):
        return {
            key: "***" if SECRET_KEY.match(str(key)) else mask_secrets(value)
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [mask_secrets(item) for item in data]
    return data


def trace_config(context: NodeContext) -> dict:
    """返回 Langfuse 回调和追踪元数据，未配置时返回空字典。"""
    global _client
    if not all(
        os.getenv(name) for name in ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")
    ):
        return {}
    try:
        from langfuse import Langfuse
        from langfuse.langchain import CallbackHandler

        if _client is None:
            _client = Langfuse(mask=mask_secrets, timeout=5)
        return {
            "callbacks": [CallbackHandler()],
            "metadata": {
                "langfuse_session_id": context.run_id,
                "langfuse_trace_name": context.node.name,
                "run_id": context.run_id,
                "node_run_id": context.node_run_id,
                "attempt_id": context.attempt_id,
            },
        }
    except Exception as error:
        logger.warning("Langfuse 追踪初始化失败：%s", error)
        return {}
