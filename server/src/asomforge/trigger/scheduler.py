# 轮询定时触发并按配置启动 Run。
# @author tianjun
import asyncio
import logging
from datetime import datetime

from asomforge.runner.contracts import Run, RunCreate
from asomforge.runner.engine import RunEngine
from asomforge.trigger.contracts import Trigger
from asomforge.trigger.service import TriggerService

logger = logging.getLogger(__name__)
TERMINAL = {"succeeded", "failed", "interrupted", "canceled"}


async def start_trigger(engine: RunEngine, trigger: Trigger) -> Run:
    """按触发模式选择新对话或复用最近线程并启动 Run。"""
    continue_run_id = None
    if trigger.mode == "threaded":
        runs = await engine.store.list_runs(trigger.workflow_id, trigger.workspace_id)
        source = next(
            (run for run in runs if run.status in TERMINAL and run.conversation_count > 0),
            None,
        )
        continue_run_id = source.id if source else None
    return await engine.start_run(
        trigger.workflow_id,
        RunCreate(
            title=trigger.title or trigger.name,
            input=trigger.input,
            workspace_id=trigger.workspace_id,
            continue_run_id=continue_run_id,
        ),
    )


class TriggerScheduler:
    """按固定轮询间隔检查到期触发并调用运行引擎。"""

    def __init__(self, service: TriggerService, engine: RunEngine, poll_seconds: float = 30):
        """注入触发服务和运行引擎。"""
        self.service = service
        self.engine = engine
        self.poll_seconds = poll_seconds

    async def run_forever(self) -> None:
        """持续轮询到期触发，取消时退出。"""
        while True:
            try:
                await self.run_due()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("定时触发轮询失败")
            await asyncio.sleep(self.poll_seconds)

    async def run_due(self, now: datetime | None = None) -> int:
        """执行所有到期触发，返回成功启动数量。"""
        started = 0
        for trigger in self.service.due(now):
            try:
                await start_trigger(self.engine, trigger)
                started += 1
            except Exception:
                logger.exception("定时触发启动失败：%s", trigger.name)
            finally:
                self.service.mark_ran(trigger.id, now)
        return started
