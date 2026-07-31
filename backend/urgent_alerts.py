"""Urgent-alerts scanner — sends real-time SMS + WhatsApp for critical events.

Runs on a scheduler every URGENT_SCAN_MINUTES (default 30). For each critical
event, records a dedupe entry in db.urgent_alerts_sent so the same event isn't
re-notified. Recipients: all active admins + dept_heads.
"""
import logging
from datetime import datetime, timezone, timedelta
from notifications import send_sms, send_whatsapp_text

logger = logging.getLogger("hm-ops.urgent")


async def _already_sent(db, key: str) -> bool:
    return await db.urgent_alerts_sent.find_one({"key": key}) is not None


async def _mark_sent(db, key: str, meta: dict):
    await db.urgent_alerts_sent.insert_one({
        "key": key,
        "sent_at": datetime.now(timezone.utc).isoformat(),
        **meta,
    })


async def _recipients(db):
    emails, phones = [], []
    async for u in db.users.find({"role": {"$in": ["admin", "dept_head"]}, "active": True}):
        if u.get("phone"):
            phones.append(u["phone"])
        if u.get("email"):
            emails.append(u["email"])
    return {"phones": phones, "emails": emails}


async def _dispatch_urgent(db, key: str, sms_text: str, meta: dict):
    if await _already_sent(db, key):
        return None
    recips = await _recipients(db)
    sms_results, wa_results = [], []
    for p in recips["phones"]:
        sms_results.append({"to": p, **send_sms(p, sms_text)})
        wa_results.append({"to": p, **send_whatsapp_text(p, sms_text)})
    await _mark_sent(db, key, {**meta, "sms_results": sms_results, "whatsapp_results": wa_results})
    await db.urgent_alerts_log.insert_one({
        "key": key,
        "sent_at": datetime.now(timezone.utc).isoformat(),
        "sms_text": sms_text,
        "recipients": recips,
        "sms_results": sms_results,
        "whatsapp_results": wa_results,
        **meta,
    })
    logger.info(f"Urgent alert dispatched: {key} → {len(recips['phones'])} phones")
    return {"sms": sms_results, "whatsapp": wa_results}


async def scan_and_dispatch(db) -> dict:
    """Scan all critical events; send urgent SMS+WhatsApp for the new ones."""
    today = datetime.now(timezone.utc).date()
    today_iso = today.isoformat()
    in_24h = (today + timedelta(days=1)).isoformat()
    in_7d = (today + timedelta(days=7)).isoformat()
    seven_days_ago = (today - timedelta(days=7)).isoformat()
    sent = []

    # 1. Newly expired certificates
    async for c in db["mod_certificates"].find({}):
        d = c.get("data", {})
        exp = d.get("expiry_date")
        if exp and exp < today_iso:
            key = f"cert_expired:{c['_id']}"
            name = d.get("certificate_name") or "Certificate"
            txt = f"🔴 HM OPS URGENT: Certificate {name} EXPIRED on {exp}. Renew immediately to avoid compliance risk."
            r = await _dispatch_urgent(db, key, txt, {"type": "cert_expired", "record_id": str(c["_id"])})
            if r:
                sent.append(key)

    # 2. PBG expired
    # 3. Tenders closing in <24h
    async for c in db["mod_tenders_published"].find({}):
        d = c.get("data", {})
        cd = d.get("closing_date")
        if cd and today_iso <= cd <= in_24h and d.get("status") in ("Reviewing", "Will Bid"):
            key = f"tender_closing_24h:{c['_id']}"
            title = d.get("tender_title") or "Tender"
            txt = f"⏰ HM OPS URGENT: Tender '{title}' closes on {cd} (within 24 hours). Assigned: {d.get('assigned_to','—')}. Submit ASAP."
            r = await _dispatch_urgent(db, key, txt, {"type": "tender_closing_24h", "record_id": str(c["_id"])})
            if r:
                sent.append(key)

    # 4. Delayed POs > 7 days
    async for c in db["mod_purchase_orders"].find({"data.status": "Delayed"}):
        d = c.get("data", {})
        po_date = d.get("po_date") or ""
        if po_date and po_date < seven_days_ago:
            key = f"po_delayed_7d:{c['_id']}"
            txt = (f"⚠️ HM OPS URGENT: PO {d.get('po_number','?')} for {d.get('buyer_name','')} "
                   f"({d.get('product_name','')}) has been in Delayed status for >7 days. "
                   f"Responsible: {d.get('responsible_person','—')}.")
            r = await _dispatch_urgent(db, key, txt, {"type": "po_delayed_7d", "record_id": str(c["_id"])})
            if r:
                sent.append(key)

    # 5. PBG expired
    async for c in db["mod_purchase_orders"].find({}):
        d = c.get("data", {})
        pbg = d.get("pbg_expiry_date")
        if pbg and pbg < today_iso:
            key = f"pbg_expired:{c['_id']}"
            txt = (f"🏦 HM OPS URGENT: PBG for PO {d.get('po_number','?')} ({d.get('buyer_name','')}) "
                   f"EXPIRED on {pbg}. Frozen capital may be forfeited — recover NOW.")
            r = await _dispatch_urgent(db, key, txt, {"type": "pbg_expired", "record_id": str(c["_id"])})
            if r:
                sent.append(key)

    return {"dispatched": sent, "count": len(sent)}
