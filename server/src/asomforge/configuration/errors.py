# 定义配置模块共享的业务错误与校验消息格式化。
# @author tianjun
from pydantic import ValidationError


class ConfigurationError(Exception):
    """携带 HTTP 状态码的配置业务错误。"""

    def __init__(self, message: str, status: int = 422):
        """保存错误消息与响应状态码。"""
        self.message = message
        self.status = status
        super().__init__(message)


def validation_message(error: ValidationError) -> str:
    """把 Pydantic 校验错误整理为中文消息。"""
    return "；".join(
        f"{'.'.join(map(str, item['loc'])) or 'config'}：{item['msg']}"
        for item in error.errors(include_input=False, include_url=False)
    )
