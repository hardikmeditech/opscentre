"""APScheduler-based nightly cron for alerts digest."""
import os
import logging
import asyncio
from datetime import datetime, timezone
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from alerts_dispatch import dispatch_daily_digest

logger = logging.getLogger("hm-ops.scheduler")

_scheduler = None


def start_scheduler(db):
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    hour = int(os.environ.get("ALERTS_CRON_HOUR", "8"))
    minute = int(os.environ.get("ALERTS_CRON_MINUTE", "0"))

    scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")

    async def _job():
        try:
            await dispatch_daily_digest(db)
        except Exception:
            logger.exception("Daily digest job failed")

    scheduler.add_job(
        _job,
        CronTrigger(hour=hour, minute=minute),
        id="daily-digest",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info(f"Scheduler started — daily digest at {hour:02d}:{minute:02d} IST")
    return scheduler


def stop_scheduler():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def next_run() -> str:
    if not _scheduler:
        return None
    job = _scheduler.get_job("daily-digest")
    return job.next_run_time.isoformat() if job and job.next_run_time else None
