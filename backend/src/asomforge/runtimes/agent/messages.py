# 把 LangChain 消息转换为平台消息并提取最终文本。
# @author tianjun
from uuid import uuid4

from asomforge.execution.contracts import AgentMessage


def message_text(message) -> str:
    """提取消息中的文本内容。"""
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "\n".join(parts)
    return str(content)


def agent_messages(messages) -> list[AgentMessage]:
    """过滤系统消息并转换为平台消息。"""
    result = []
    for message in messages:
        role = getattr(message, "type", "")
        if role == "system":
            continue
        message_id = getattr(message, "id", None)
        if not message_id:
            message_id = str(uuid4())
            message.id = message_id
        if role == "ai":
            result.append(
                AgentMessage(
                    id=message_id,
                    role="assistant",
                    content=message_text(message),
                    tool_calls=[
                        {
                            "id": call.get("id"),
                            "name": call.get("name"),
                            "args": call.get("args", {}),
                        }
                        for call in (getattr(message, "tool_calls", None) or [])
                    ],
                )
            )
        elif role == "tool":
            result.append(
                AgentMessage(
                    id=message_id,
                    role="tool",
                    content=message_text(message),
                    tool_name=getattr(message, "name", None),
                    tool_call_id=getattr(message, "tool_call_id", None),
                )
            )
        elif role == "human":
            result.append(AgentMessage(id=message_id, role="user", content=message_text(message)))
    return result


def final_text(messages) -> str:
    """取最后一条有文本的 AI 消息。"""
    for message in reversed(messages):
        if getattr(message, "type", "") == "ai":
            text = message_text(message).strip()
            if text:
                return text
    return ""
