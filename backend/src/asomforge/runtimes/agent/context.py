# 组装节点系统提示并实现接近上下文上限时的历史摘要。
# @author tianjun
from langchain_core.messages import HumanMessage, SystemMessage

SUMMARY_PROMPT = (
    "请压缩下面的 Agent 历史，保留已确认的目标、约束、关键决策、用户回答、"
    "未完成事项和产物引用。不要添加新信息，用简洁中文输出。"
)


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


def make_pre_model_hook(model, context_window: int, max_output_tokens: int):
    """创建按字符预算压缩历史的 pre_model_hook。"""

    async def compact(state: dict) -> dict:
        """在模型调用前压缩较早消息并保留最近对话。"""
        messages = list(state.get("messages", []))
        budget = max(4000, int((context_window - max_output_tokens) * 1.8 * 0.8))
        total = sum(len(message_text(message)) for message in messages)
        if total <= budget or len(messages) <= 8:
            return {"llm_input_messages": messages}
        recent = messages[-8:]
        older = messages[:-8]
        transcript = "\n".join(
            f"{getattr(message, 'type', 'message')}: {message_text(message)}" for message in older
        )[: budget // 2]
        try:
            response = await model.ainvoke(
                [SystemMessage(content=SUMMARY_PROMPT), HumanMessage(content=transcript)]
            )
            summary = message_text(response).strip() or "较早历史已省略。"
        except Exception:
            summary = "较早历史已省略。"
        compacted = [SystemMessage(content=f"历史摘要：{summary}"), *recent]
        while (
            len(compacted) > 1 and sum(len(message_text(message)) for message in compacted) > budget
        ):
            compacted.pop(1)
        return {"messages": compacted, "llm_input_messages": compacted}

    return compact
