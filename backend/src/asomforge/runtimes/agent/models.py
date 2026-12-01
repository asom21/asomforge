# 把大模型连接配置转换为 LangChain ChatModel。
# @author tianjun
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI

from asomforge.configuration.errors import ConfigurationError


def build_chat_model(config: dict, timeout: float):
    """按协议创建支持工具调用的 LangChain ChatModel。"""
    protocol = config.get("protocol", "openai-chat-completions")
    model_id = str(config.get("default_model_id") or "").strip()
    if not model_id:
        raise ConfigurationError("模型连接没有默认模型")
    base_url = str(config.get("base_url", "")).rstrip("/")
    api_key = str(config.get("api_key") or "not-needed")
    if protocol == "anthropic-messages":
        if base_url.endswith("/v1"):
            base_url = base_url[:-3]
        return ChatAnthropic(
            model=model_id,
            base_url=base_url,
            api_key=api_key,
            max_retries=0,
            timeout=timeout,
        )
    return ChatOpenAI(
        model=model_id,
        base_url=base_url,
        api_key=api_key,
        use_responses_api=protocol == "openai-responses",
        max_retries=0,
        timeout=timeout,
    )
