"""Async AI report jobs — store job status in MongoDB, poll for completion.

Solves the Cloudflare 60s edge timeout on the /api/ai/weekly-report endpoint.
"""
import uuid
import logging
import asyncio
from datetime import datetime, timezone
from ai_brain import generate_weekly_report

logger = logging.getLogger("hm-ops.ai_jobs")


async def create_job(db, user: dict) -> str:
    job_id = str(uuid.uuid4())
    await db.ai_jobs.insert_one({
        "job_id": job_id,
        "status": "queued",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_by": user["email"],
        "result": None,
        "error": None,
    })
    return job_id


async def run_job(db, job_id: str, user_email: str):
    """Background task — updates job status as it progresses."""
    try:
        await db.ai_jobs.update_one(
            {"job_id": job_id},
            {"$set": {"status": "running", "started_at": datetime.now(timezone.utc).isoformat()}},
        )
        result = await generate_weekly_report(db)
        # Also save into ai_reports collection
        await db.ai_reports.insert_one({
            "report_markdown": result["report_markdown"],
            "snapshot_summary": result["snapshot_summary"],
            "generated_at": result["generated_at"],
            "generated_by": user_email,
        })
        await db.ai_jobs.update_one(
            {"job_id": job_id},
            {"$set": {
                "status": "done",
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "result": result,
            }},
        )
        logger.info(f"AI job {job_id} completed successfully")
    except Exception as e:
        logger.exception(f"AI job {job_id} failed")
        await db.ai_jobs.update_one(
            {"job_id": job_id},
            {"$set": {
                "status": "failed",
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "error": str(e),
            }},
        )


async def get_job(db, job_id: str) -> dict:
    job = await db.ai_jobs.find_one({"job_id": job_id}, {"_id": 0})
    return job
