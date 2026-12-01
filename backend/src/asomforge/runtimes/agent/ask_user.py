# 提供节点内暂停并向用户提问的内置工具。
# @author tianjun
from langchain_core.tools import tool
from langgraph.types import interrupt


@tool
def ask_user(question: str) -> str:
    """当任务信息不足时向用户提问，等待回答后继续。"""
    answer = interrupt({"question": question})
    return str(answer)
