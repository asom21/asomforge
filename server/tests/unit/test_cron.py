# 验证五段 cron 表达式的解析和下一次时间计算。
# @author tianjun
from datetime import UTC, datetime

import pytest

from asomforge.schedule.cron import next_after


def local_moment(month: int, day: int, hour: int, minute: int) -> datetime:
    timezone = datetime.now().astimezone().tzinfo
    return datetime(2026, month, day, hour, minute, tzinfo=timezone)


def test_cron_daily_time_returns_next_local_slot():
    moment = local_moment(1, 15, 8, 30).astimezone(UTC)
    result = next_after("15 9 * * *", moment)
    assert result == local_moment(1, 15, 9, 15).astimezone(UTC)


def test_cron_step_minutes_skips_past_slots():
    moment = local_moment(1, 15, 10, 2).astimezone(UTC)
    assert next_after("*/5 * * * *", moment) == local_moment(1, 15, 10, 5).astimezone(UTC)


def test_cron_day_or_weekday_uses_earlier_match():
    moment = local_moment(1, 13, 10, 0).astimezone(UTC)
    assert next_after("0 9 15 * 1", moment) == local_moment(1, 15, 9, 0).astimezone(UTC)


def test_cron_weekday_seven_is_sunday():
    moment = local_moment(1, 17, 10, 0).astimezone(UTC)
    assert next_after("0 9 * * 7", moment) == local_moment(1, 18, 9, 0).astimezone(UTC)


@pytest.mark.parametrize(
    "expression",
    ["* * *", "60 * * * *", "*/0 * * * *", "a b c d e", "5/10 * * * *", "0 0 32 * *"],
)
def test_cron_rejects_invalid_expressions(expression):
    with pytest.raises(ValueError):
        next_after(expression, datetime.now(UTC))
