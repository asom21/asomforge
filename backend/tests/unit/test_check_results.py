# 验证检查结果的运行时类型、详情约束与现有字段省略语义。
# @author tianjun
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from asomforge.configuration.checks import contracts as checks


def result_fields():
    return dict(
        status="passed",
        code="connected",
        message="通过",
        resource_id="",
        revision=0,
        cwd="",
        checked_at=datetime.now(UTC),
    )


def test_details_reject_unknown_fields_and_invalid_counts():
    for values in (
        {"transport": "stdio", "protocol": "v1", "toolz": 1},
        {"transport": "stdio", "protocol": "v1", "tools": -1},
        {"transport": "stdio", "protocol": "v1", "tools": True},
        {"transport": "stdio", "protocol": "v1", "tools": "1"},
    ):
        with pytest.raises(ValidationError):
            checks.McpCheckDetails(**values)
    with pytest.raises(ValidationError):
        checks.CheckOutcome(status="passsed", code="connected", message="通过")
    with pytest.raises(ValidationError):
        checks.CheckResult(**result_fields(), details={"models": 2})


def test_optional_details_preserve_zero_and_omission():
    details = checks.McpCheckDetails(transport="stdio", protocol="v1", tools=0)
    assert details.model_dump(mode="json") == {"transport": "stdio", "protocol": "v1", "tools": 0}
    details = checks.ModelCheckDetails(model_id="alpha", latency_ms=0, persisted=False)
    assert details.model_dump(mode="json") == {
        "mode": "generation",
        "model_id": "alpha",
        "latency_ms": 0,
        "persisted": False,
    }
    with pytest.raises(ValidationError):
        checks.ModelCheckDetails(model_id="alpha", latency_ms=0, persisted="false")
    with pytest.raises(ValidationError):
        checks.CheckResult(**result_fields(), details={"response_preview": "不完整"})


def test_draft_zero_metadata_allowed():
    result = checks.CheckResult(
        **result_fields(),
        details=checks.ModelCheckDetails(model_id="", latency_ms=0, persisted=False),
    )
    assert result.revision == 0
    assert result.resource_id == ""
    assert result.details.model_id == ""
    with pytest.raises(ValidationError):
        result.status = "unknown"


def test_running_event_has_only_running_fields():
    event = checks.CheckRunningEvent(message="正在检查")
    assert event.model_dump(mode="json") == {"status": "running", "message": "正在检查"}
    with pytest.raises(ValidationError):
        checks.CheckRunningEvent(message="正在检查", details={})
