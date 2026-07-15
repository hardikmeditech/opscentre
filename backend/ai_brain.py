"""AI Weekly Report Generator using Claude Sonnet 4.6 via Emergent LLM key."""
import os
import logging
from datetime import datetime, timezone, timedelta
from emergentintegrations.llm.chat import LlmChat, UserMessage

logger = logging.getLogger(__name__)


async def gather_snapshot(db):
    """Pull a compact, structured snapshot of ops data for the AI to analyze."""
    snapshot = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "modules": {},
    }
    one_week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    today_iso = datetime.now(timezone.utc).date().isoformat()
    in_30_days = (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat()
    in_60_days = (datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat()
    in_90_days = (datetime.now(timezone.utc) + timedelta(days=90)).date().isoformat()

    module_keys = [
        "purchase_orders", "supply_sheet", "tasks", "dispatch", "production",
        "expenses", "samples", "material_received", "rnd", "sales", "products",
        "procurement_quotations", "tenders_published", "tender_bidding",
        "tender_quoted_prices", "certificates", "engineer_expense", "sales_conversion",
    ]
    for mk in module_keys:
        coll = db[f"mod_{mk}"]
        total = await coll.count_documents({})
        recent = await coll.count_documents({"created_at": {"$gte": one_week_ago}})
        delayed = await coll.count_documents({"data.status": {"$in": ["Delayed", "Pending", "On Hold"]}})
        snapshot["modules"][mk] = {
            "total": total,
            "recent_7d": recent,
            "delayed_or_pending": delayed,
        }
        # sample 5 recent
        cursor = coll.find({}, {"_id": 0, "data": 1, "created_at": 1}).sort("created_at", -1).limit(5)
        items = await cursor.to_list(5)
        snapshot["modules"][mk]["samples"] = [it.get("data", {}) for it in items]

    # certificate expiry
    certs = await db["mod_certificates"].find({}, {"_id": 0, "data": 1}).to_list(500)
    expiring_30 = []
    expiring_60 = []
    expiring_90 = []
    expired = []
    for c in certs:
        d = c.get("data", {})
        exp = d.get("expiry_date")
        if not exp:
            continue
        name = d.get("certificate_name") or d.get("product_name") or "Certificate"
        if exp < today_iso:
            expired.append({"certificate": name, "expiry": exp})
        elif exp <= in_30_days:
            expiring_30.append({"certificate": name, "expiry": exp})
        elif exp <= in_60_days:
            expiring_60.append({"certificate": name, "expiry": exp})
        elif exp <= in_90_days:
            expiring_90.append({"certificate": name, "expiry": exp})
    snapshot["certificate_alerts"] = {
        "expired": expired,
        "expiring_30d": expiring_30,
        "expiring_60d": expiring_60,
        "expiring_90d": expiring_90,
    }

    # task by person
    tasks = await db["mod_tasks"].find({}, {"_id": 0, "data": 1}).to_list(500)
    by_person = {}
    for t in tasks:
        d = t.get("data", {})
        person = d.get("assigned_to") or "Unassigned"
        status = d.get("status") or "Unknown"
        by_person.setdefault(person, {"total": 0, "pending": 0, "delayed": 0})
        by_person[person]["total"] += 1
        if status in ("Not Started", "In Progress", "On Hold"):
            by_person[person]["pending"] += 1
        if status == "Delayed":
            by_person[person]["delayed"] += 1
    snapshot["tasks_by_person"] = by_person

    return snapshot


def build_prompt(snapshot: dict) -> str:
    return f"""You are the AI Brain for HARDIK MEDITECH OPS CONTROL — an internal ERP platform.

Below is a real-time operational snapshot of the company across all 18 modules. Analyze it and produce a concise, action-oriented WEEKLY OWNER REPORT.

OUTPUT FORMAT — return Markdown with these exact sections (use ## for each):
## 1. Critical Alerts
## 2. Delayed Work
## 3. Department Performance
## 4. Staff Performance
## 5. Financial / Expense Observations
## 6. Tender Opportunities
## 7. Sales Conversion Issues
## 8. Stock / Production Risks
## 9. Recommended Actions for Owner

Rules:
- Be specific. Cite numbers, PO names, customer names, product names from the data.
- Highlight items needing owner attention this week.
- Keep each section under 6 bullet points.
- Use plain Markdown — no code blocks, no JSON.
- If a section has no data, state "No issues detected." and move on.

OPERATIONAL SNAPSHOT:
{snapshot}
"""


async def generate_weekly_report(db) -> dict:
    snapshot = await gather_snapshot(db)
    api_key = os.environ.get("EMERGENT_LLM_KEY")
    if not api_key:
        raise RuntimeError("EMERGENT_LLM_KEY not configured")

    chat = LlmChat(
        api_key=api_key,
        session_id=f"weekly-report-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}",
        system_message="You are a senior operations analyst producing weekly reports for the company owner. Be precise, factual, and actionable.",
    ).with_model("anthropic", "claude-sonnet-4-6")

    user_msg = UserMessage(text=build_prompt(snapshot))

    full_text = ""
    try:
        # Non-streaming for simple buffered report
        resp = await chat.send_message(user_msg)
        full_text = resp if isinstance(resp, str) else str(resp)
    except Exception:
        logger.exception("AI weekly report generation failed")
        raise

    return {
        "report_markdown": full_text,
        "snapshot_summary": {
            "modules": {k: v.get("total", 0) for k, v in snapshot["modules"].items()},
            "cert_alerts": {
                "expired": len(snapshot["certificate_alerts"]["expired"]),
                "expiring_30d": len(snapshot["certificate_alerts"]["expiring_30d"]),
                "expiring_60d": len(snapshot["certificate_alerts"]["expiring_60d"]),
                "expiring_90d": len(snapshot["certificate_alerts"]["expiring_90d"]),
            },
        },
        "generated_at": snapshot["generated_at"],
    }
