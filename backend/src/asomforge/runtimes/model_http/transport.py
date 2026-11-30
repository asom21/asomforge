# 适配模型 HTTP 地址、认证、请求与错误映射。
# @author tianjun
import json

import httpx

from asomforge.configuration.models.contracts import ModelConfig, ModelConnectionFailure

TEST_PROMPT = "请只回复：连接成功。不要执行命令或修改文件。"
RESPONSE_LIMIT = 4 * 1024 * 1024


def endpoint(config: ModelConfig, operation: str) -> str:
    """拼接协议操作地址并处理 Anthropic /v1。"""
    base = str(config.base_url).rstrip("/")
    if config.protocol == "anthropic-messages" and not base.endswith("/v1"):
        base += "/v1"
    return base + "/" + operation


def auth_headers(config: ModelConfig) -> dict[str, str]:
    """按协议生成认证与版本请求头。"""
    if config.protocol == "anthropic-messages":
        headers = {"anthropic-version": "2023-06-01"}
        if config.api_key:
            headers["x-api-key"] = config.api_key
        return headers
    return {"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}


def http_failure(status: int, body: bytes) -> ModelConnectionFailure:
    """把 HTTP 状态映射为模型连接失败码。"""
    if status in (401, 403):
        return ModelConnectionFailure("auth", "端点拒绝认证，请检查 API Key 与访问权限")
    if status == 429:
        return ModelConnectionFailure("rate_limit", "端点限流或额度不足，请检查额度并稍后手动重试")
    if status in (400, 404):
        try:
            error = json.loads(body).get("error", {})
            code = error.get("code") or error.get("type") if isinstance(error, dict) else None
        except (ValueError, AttributeError, RecursionError):
            code = None
        if code in ("model_not_found", "unknown_model", "invalid_model", "model_not_available"):
            return ModelConnectionFailure(
                "model", "端点未找到指定模型或无权使用，请核对模型 ID 与权限"
            )
    if status in (400, 422):
        return ModelConnectionFailure(
            "parameters", "端点不接受请求参数，请检查输出 token 字段、预算或推理档位；未自动重试"
        )
    if 300 <= status < 400 or status in (404, 405, 415, 501):
        return ModelConnectionFailure(
            "protocol", "端点路径或协议不匹配，请核对协议根地址；不跟随重定向"
        )
    return ModelConnectionFailure("provider", "模型服务返回异常状态，请检查服务可用性后手动重试")


async def request_json(
    config: ModelConfig, method: str, operation: str, timeout: float, payload: dict | None = None
):
    """流式读取 JSON 响应并限制解压后大小。"""
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            async with client.stream(
                method, endpoint(config, operation), headers=auth_headers(config), json=payload
            ) as response:
                body = bytearray()
                # aiter_bytes 返回解压后的字节，Content-Length 无法约束该上限。
                async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                    if len(body) + len(chunk) > RESPONSE_LIMIT:
                        raise ModelConnectionFailure(
                            "response_too_large", "端点响应超过解压后 4MiB 上限，已关闭连接"
                        )
                    body.extend(chunk)
                if not 200 <= response.status_code < 300:
                    raise http_failure(response.status_code, bytes(body))
        try:
            data = json.loads(body)
        except (ValueError, UnicodeError, RecursionError) as error:
            raise ModelConnectionFailure("protocol", "端点未返回合法的协议 JSON 响应") from error
        if not isinstance(data, dict):
            raise ModelConnectionFailure("protocol", "端点响应必须是协议 JSON 对象")
        return data
    except httpx.TimeoutException as error:
        raise ModelConnectionFailure("timeout", "模型请求超时，已关闭本次连接") from error
    except httpx.DecodingError as error:
        raise ModelConnectionFailure("protocol", "端点响应压缩或编码无效") from error
    except httpx.RequestError as error:
        raise ModelConnectionFailure(
            "network", "无法连接模型服务，请检查地址、DNS、TLS 和网络连接"
        ) from error
    except (ValueError, UnicodeError) as error:
        raise ModelConnectionFailure(
            "parameters", "请求地址或凭据格式无效，请核对连接配置"
        ) from error
