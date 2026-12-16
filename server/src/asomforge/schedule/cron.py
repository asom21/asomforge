# 解析五段 cron 表达式并计算下一次本地时间匹配。
# @author tianjun
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

FIELD_LIMITS = (
    ("分钟", 0, 59),
    ("小时", 0, 23),
    ("日期", 1, 31),
    ("月份", 1, 12),
    ("星期", 0, 7),
)
SEARCH_DAYS = 366 * 5


@dataclass(frozen=True)
class CronSchedule:
    """保存解析后的 cron 字段集合与通配标记。"""

    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    day_restricted: bool
    weekday_restricted: bool

    def day_matches(self, moment: datetime) -> bool:
        """按标准 cron 语义判断日期是匹配日期或匹配星期。"""
        if moment.month not in self.months:
            return False
        day_match = moment.day in self.days
        weekday = (moment.weekday() + 1) % 7
        weekday_match = weekday in self.weekdays
        if self.day_restricted and self.weekday_restricted:
            return day_match or weekday_match
        return day_match and weekday_match


def parse(expression: str) -> CronSchedule:
    """解析「分 时 日 月 周」表达式，非法输入抛出 ValueError。"""
    parts = expression.split()
    if len(parts) != 5:
        raise ValueError("cron 表达式需要 5 段：分 时 日 月 周")
    parsed = [
        _parse_field(part, label, low, high)
        for part, (label, low, high) in zip(parts, FIELD_LIMITS, strict=True)
    ]
    weekdays = frozenset(0 if value == 7 else value for value in parsed[4])
    return CronSchedule(
        minutes=frozenset(parsed[0]),
        hours=frozenset(parsed[1]),
        days=frozenset(parsed[2]),
        months=frozenset(parsed[3]),
        weekdays=weekdays,
        day_restricted=parts[2] != "*",
        weekday_restricted=parts[4] != "*",
    )


def validate(expression: str) -> str:
    """校验 cron 表达式并返回去除首尾空白的文本。"""
    text = expression.strip()
    if not text:
        raise ValueError("请填写 cron 表达式")
    parse(text)
    return text


def next_after(expression: str, moment: datetime) -> datetime:
    """返回严格晚于给定时刻的下一个匹配时间，按本机时区解释。"""
    schedule = parse(expression)
    local = moment.astimezone().replace(second=0, microsecond=0)
    candidate = local + timedelta(minutes=1)
    for _ in range(SEARCH_DAYS):
        day = candidate.date()
        if schedule.day_matches(candidate):
            slot = _next_slot(schedule, candidate)
            if slot is not None:
                return slot.astimezone(UTC)
        candidate = datetime.combine(day + timedelta(days=1), time.min, tzinfo=local.tzinfo)
    raise ValueError("cron 表达式在五年内没有匹配时间")


def _next_slot(schedule: CronSchedule, candidate: datetime) -> datetime | None:
    """在当天寻找不早于候选时刻的第一个小时和分钟组合。"""
    for hour in sorted(schedule.hours):
        if hour < candidate.hour:
            continue
        minute_floor = candidate.minute if hour == candidate.hour else 0
        for minute in sorted(schedule.minutes):
            if minute < minute_floor:
                continue
            return candidate.replace(hour=hour, minute=minute)
    return None


def _parse_field(raw: str, label: str, low: int, high: int) -> set[int]:
    """解析单个 cron 字段的通配、列表、范围与步长。"""
    values: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"cron {label}字段包含空项")
        base, _, step_text = part.partition("/")
        step = 1
        if step_text:
            if not step_text.isdigit() or int(step_text) < 1:
                raise ValueError(f"cron {label}字段步长不合法：{part}")
            step = int(step_text)
        if base == "*":
            start, end = low, high
        elif "-" in base:
            start_text, end_text = base.split("-", 1)
            if not start_text.isdigit() or not end_text.isdigit():
                raise ValueError(f"cron {label}字段范围不合法：{part}")
            start, end = int(start_text), int(end_text)
        elif base.isdigit():
            if step_text:
                raise ValueError(f"cron {label}字段不能对单个数值设置步长：{part}")
            start = end = int(base)
        else:
            raise ValueError(f"cron {label}字段不合法：{part}")
        if start < low or end > high or start > end:
            raise ValueError(f"cron {label}字段超出范围 {low}-{high}：{part}")
        values.update(range(start, end + 1, step))
    return values
