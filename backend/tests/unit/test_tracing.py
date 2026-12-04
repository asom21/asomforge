# 验证 Langfuse 追踪的环境开关与凭据脱敏。
# @author tianjun
from types import SimpleNamespace

from asomforge.runtimes.agent.tracing import mask_secrets, trace_config


def test_mask_secrets_redacts_nested_credentials():
    data = {
        "api_key": "sk-1",
        "messages": [{"content": "hello", "authorization": "Bearer x"}],
        "usage": {"input_tokens": 10},
        "password": "p",
    }
    masked = mask_secrets(data)
    assert masked["api_key"] == "***"
    assert masked["messages"][0]["authorization"] == "***"
    assert masked["messages"][0]["content"] == "hello"
    assert masked["usage"]["input_tokens"] == 10
    assert masked["password"] == "***"


def test_trace_config_is_disabled_without_env(monkeypatch):
    for name in ("LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    context = SimpleNamespace(
        run_id="run",
        node_run_id="node-run",
        attempt_id="attempt",
        node=SimpleNamespace(name="分析"),
    )
    assert trace_config(context) == {}
