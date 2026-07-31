"""APScheduler-based nightly cron for alerts digest + urgent scanner."""
import os
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from alerts_dispatch import dispatch_daily_digest
from urgent_alerts import scan_and_dispatch

logger = logging.getLogger("hm-ops.scheduler")

_scheduler = None


def start_scheduler(db):
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    hour = int(os.environ.get("ALERTS_CRON_HOUR", "8"))
    minute = int(os.environ.get("ALERTS_CRON_MINUTE", "0"))
    urgent_minutes = int(os.environ.get("URGENT_SCAN_MINUTES", "30"))

    scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")

    async def _digest_job():
        try:
            await dispatch_daily_digest(db)
        except Exception:
            logger.exception("Daily digest job failed")

    async def _urgent_job():
        try:
            await scan_and_dispatch(db)
        except Exception:
            logger.exception("Urgent alerts scan failed")

    scheduler.add_job(
        _digest_job, CronTrigger(hour=hour, minute=minute),
        id="daily-digest", replace_existing=True, misfire_grace_time=3600,
    )
    scheduler.add_job(
        _urgent_job, IntervalTrigger(minutes=urgent_minutes),
        id="urgent-scan", replace_existing=True, misfire_grace_time=600,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info(f"Scheduler started — daily digest at {hour:02d}:{minute:02d} IST, urgent scan every {urgent_minutes}m")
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


def next_urgent_run() -> str:
    if not _scheduler:
        return None
    job = _scheduler.get_job("urgent-scan")
    return job.next_run_time.isoformat() if job and job.next_run_time else None
