# 轮询定时任务并按实例空闲情况启动 Run 或记录跳过。
# @author tianjun
import asyncio
import logging
from datetime import datetime

from asomforge.configuration.errors import ConfigurationError
from asomforge.runner.contracts import Run, RunCreate
from asomforge.runner.engine import RunEngine
from asomforge.schedule.contracts import LastRunStatus, ScheduledTask
from asomforge.schedule.service import ScheduleService

logger = logging.getLogger(__name__)
DEFAULT_POLL_SECONDS = 30


async def start_task(engine: RunEngine, task: ScheduledTask) -> Run:
    """按定时任务配置在绑定组织实例上启动一次普通 Run。"""
    return await engine.start_run(
        task.organization_instance_id,
        RunCreate(title=task.title or task.name, input=task.input),
    )


class ScheduleScheduler:
    """按固定轮询间隔检查到期定时任务并调用运行引擎。"""

    def __init__(
        self,
        service: ScheduleService,
        engine: RunEngine,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
    ):
        """注入定时任务服务和运行引擎。"""
        self.service = service
        self.engine = engine
        self.poll_seconds = poll_seconds

    async def run_forever(self) -> None:
        """持续轮询到期任务，取消时退出。"""
        while True:
            try:
                await self.run_due()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("定时任务轮询失败")
            await asyncio.sleep(self.poll_seconds)

    async def run_due(self, now: datetime | None = None) -> int:
        """执行所有到期任务，忙碌实例跳过并记录结果，返回成功启动数量。"""
        started = 0
        for task in self.service.due(now):
            status: LastRunStatus = "started"
            message = ""
            try:
                await start_task(self.engine, task)
                started += 1
            except ConfigurationError as error:
                if error.status == 409:
                    status = "skipped"
                    message = error.message
                else:
                    status = "failed"
                    message = error.message
                    logger.exception("定时任务启动失败：%s", task.name)
            except Exception:
                status = "failed"
                message = "定时任务启动失败"
                logger.exception("定时任务启动失败：%s", task.name)
            finally:
                self.service.mark_ran(task.id, status, message, now)
        return started
