# 构造文本生成请求并解析三种协议响应。
# @author tianjun
from asomforge.configuration.checks.contracts import CheckOutcome, ModelResponseDetails
from asomforge.configuration.models.contracts import (
    ModelConfig,
    ModelConnectionFailure,
    ModelEntry,
)
from asomforge.runtimes.model_http.transport import TEST_PROMPT, request_json


def generation_payload(
    config: ModelConfig, model: ModelEntry, reasoning_effort: str | None
) -> tuple[str, dict]:
    """按协议构造固定文本生成请求。"""
    budget = min(model.max_output_tokens or 1024, 1024)
    payload = {"model": model.id}
    effort = (
        model.reasoning_efforts.get(reasoning_effort)
        if reasoning_effort and isinstance(model.reasoning_efforts, dict)
        else None
    )
    if config.protocol == "openai-responses":
        operation = "responses"
        payload.update(input=[{"role": "user", "content": TEST_PROMPT}], max_output_tokens=budget)
        if effort is not None:
            payload["reasoning"] = {"effort": effort}
    else:
        payload["messages"] = [{"role": "user", "content": TEST_PROMPT}]
        if config.protocol == "anthropic-messages":
            operation = "messages"
            payload["max_tokens"] = budget
        else:
            operation = "chat/completions"
            payload[config.output_token_field] = budget
            if effort is not None:
                payload["reasoning_effort"] = effort
    return operation, payload


def generation_text(protocol: str, data: dict) -> tuple[str, bool, bool]:
    """解析三种协议的文本、工具调用与截断状态。"""
    try:
        if protocol == "openai-chat-completions":
            choices = data["choices"]
            if not isinstance(choices, list):
                raise ValueError
            if not choices:
                return "", False, False
            choice = choices[0]
            message = choice["message"]
            text = message.get("content")
            if text is None:
                text = ""
            if not isinstance(text, str):
                raise ValueError
            tools = bool(message.get("tool_calls") or message.get("function_call"))
            return text, tools, choice.get("finish_reason") == "length"
        if protocol == "openai-responses":
            if "status" in data and data["status"] not in ("completed", "incomplete"):
                raise ModelConnectionFailure(
                    "protocol", "Responses 请求未成功完成，请检查端点协议和服务状态"
                )
            output = data["output"]
            if not isinstance(output, list):
                raise ValueError
            text, tools = [], False
            for item in output:
                if item.get("type") == "message":
                    for part in item["content"]:
                        if part.get("type") == "output_text":
                            if not isinstance(part["text"], str):
                                raise ValueError
                            text.append(part["text"])
                elif item.get("type", "").endswith("_call"):
                    tools = True
            return "".join(text), tools, data.get("status") == "incomplete"
        blocks = data["content"]
        if not isinstance(blocks, list):
            raise ValueError
        text, tools = [], False
        for block in blocks:
            if block.get("type") == "text":
                if not isinstance(block["text"], str):
                    raise ValueError
                text.append(block["text"])
            if block.get("type") == "tool_use":
                tools = True
        return "".join(text), tools, data.get("stop_reason") == "max_tokens"
    except (KeyError, ValueError, TypeError, AttributeError, IndexError) as error:
        raise ModelConnectionFailure(
            "protocol", "端点响应不符合所选生成协议，请核对地址和协议"
        ) from error


async def generate_text(
    config: ModelConfig, model: ModelEntry, reasoning_effort: str | None, timeout: float
) -> CheckOutcome:
    """发送测试请求并生成类型化检查结论。"""
    operation, payload = generation_payload(config, model, reasoning_effort)
    data = await request_json(config, "POST", operation, timeout, payload)
    text, tools, truncated = generation_text(config.protocol, data)
    preview = text.strip()
    if config.api_key:
        preview = preview.replace(config.api_key, "[已隐藏凭据]")
    details = ModelResponseDetails(response_preview=preview[:240] if preview else None)
    if tools:
        status, code, message = (
            "limited",
            "tool_response",
            "收到工具调用响应，本次未确认文本回复；不会执行工具",
        )
    elif truncated:
        status, code, message = "limited", "output_limit", "本次输出预算耗尽，未确认完整文本回复"
    elif not text.strip():
        status, code, message = "limited", "empty_response", "端点返回空响应，未确认文本回复"
    elif text.strip().rstrip("。.").strip() == "连接成功":
        status, code, message = "passed", "generation", "模型按约定回复连接成功，文本连通性测试通过"
    else:
        status, code, message = (
            "limited",
            "unexpected_text",
            "已收到模型回复，但未按约定返回连接成功",
        )
    return CheckOutcome(status=status, code=code, message=message, details=details)
