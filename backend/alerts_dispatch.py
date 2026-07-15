"""Alert dispatch — build a daily digest and send it to recipients."""
import os
import logging
from datetime import datetime, timezone, timedelta
from typing import List
from notifications import send_email_sendgrid, send_whatsapp_text

logger = logging.getLogger("hm-ops.alerts")


async def collect_alerts(db) -> dict:
    """Return dict with today's alerts categorized."""
    today_iso = datetime.now(timezone.utc).date().isoformat()
    in_7 = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
    in_30 = (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat()

    result = {"cert_expired": [], "cert_expiring": [], "delayed_pos": [], "tender_closing": [], "pbg_expiring": []}

    async for c in db["mod_certificates"].find({}):
        d = c.get("data", {})
        exp = d.get("expiry_date")
        if not exp:
            continue
        name = d.get("certificate_name") or d.get("product_name") or "Certificate"
        applies = d.get("applies_to_products") or ""
        if exp < today_iso:
            result["cert_expired"].append({"certificate_name": name, "applies_to": applies, "expiry": exp, "record_id": str(c["_id"])})
        elif exp <= in_30:
            result["cert_expiring"].append({"certificate_name": name, "applies_to": applies, "expiry": exp, "record_id": str(c["_id"])})

    async for c in db["mod_purchase_orders"].find({"data.status": "Delayed"}).limit(50):
        d = c.get("data", {})
        result["delayed_pos"].append({
            "po_number": d.get("po_number"),
            "product": d.get("product_name"),
            "buyer": d.get("buyer_name"),
            "responsible_person": d.get("responsible_person"),
            "record_id": str(c["_id"]),
        })

    # PBG expiring in 30 days
    async for c in db["mod_purchase_orders"].find({}).limit(500):
        d = c.get("data", {})
        pbg = d.get("pbg_expiry_date")
        if pbg and pbg <= in_30:
            result["pbg_expiring"].append({
                "po_number": d.get("po_number"),
                "buyer": d.get("buyer_name"),
                "pbg_expiry": pbg,
                "record_id": str(c["_id"]),
            })

    async for c in db["mod_tenders_published"].find({}).limit(200):
        d = c.get("data", {})
        cd = d.get("closing_date")
        if cd and today_iso <= cd <= in_7 and d.get("status") in ("Reviewing", "Will Bid"):
            result["tender_closing"].append({
                "tender_id": d.get("tender_id"),
                "title": d.get("tender_title"),
                "closing_date": cd,
                "assigned_to": d.get("assigned_to"),
                "record_id": str(c["_id"]),
            })

    return result


def render_digest_html(alerts: dict) -> str:
    def section(title, items, render_item):
        if not items:
            return ""
        rows = "".join(f"<li>{render_item(i)}</li>" for i in items)
        return f"<h3 style='color:#0f172a;margin-top:20px'>{title} ({len(items)})</h3><ul>{rows}</ul>"

    total = sum(len(v) for v in alerts.values())
    html = f"""
<div style="font-family:Arial,sans-serif;color:#334155;max-width:640px;margin:0 auto">
  <div style="background:#0f172a;color:white;padding:20px 24px;border-radius:8px 8px 0 0">
    <div style="font-size:11px;letter-spacing:2px;text-transform:uppercase;opacity:0.7">HARDIK MEDITECH</div>
    <div style="font-size:20px;font-weight:700;margin-top:4px">Daily Ops Digest</div>
    <div style="font-size:13px;opacity:0.75;margin-top:6px">{datetime.now(timezone.utc).strftime('%A, %d %B %Y')} · {total} items need attention</div>
  </div>
  <div style="background:white;padding:24px;border:1px solid #e2e8f0;border-top:none;border-radius:0 0 8px 8px">
    {section('Certificates Expired', alerts['cert_expired'], lambda i: f"<b>{i['certificate_name']}</b> — expired on {i['expiry']}" + (f" · applies to: {i['applies_to'][:80]}" if i.get('applies_to') else ""))}
    {section('Certificates Expiring (30 days)', alerts['cert_expiring'], lambda i: f"<b>{i['certificate_name']}</b> — expires {i['expiry']}" + (f" · applies to: {i['applies_to'][:80]}" if i.get('applies_to') else ""))}
    {section('PBG Expiring (30 days)', alerts.get('pbg_expiring', []), lambda i: f"<b>{i['po_number']}</b> — PBG expires {i['pbg_expiry']} · {i.get('buyer','')}")}
    {section('Delayed Purchase Orders', alerts['delayed_pos'], lambda i: f"<b>{i['po_number']}</b> — {i.get('product','')} · {i.get('buyer','')} · owner: {i.get('responsible_person','—')}")}
    {section('Tenders Closing (7 days)', alerts['tender_closing'], lambda i: f"<b>{i['title']}</b> ({i.get('tender_id','')}) — closes {i['closing_date']} · assignee: {i.get('assigned_to','—')}")}
    {'<p style="color:#10b981;margin-top:20px">✓ All clear — no critical alerts today.</p>' if total == 0 else ''}
  </div>
  <div style="text-align:center;font-size:11px;color:#94a3b8;margin-top:12px">
    HARDIK MEDITECH OPS CONTROL · Automated daily digest
  </div>
</div>
"""
    return html


def render_digest_whatsapp(alerts: dict) -> str:
    """Compact plain-text version for WhatsApp (4000 char limit)."""
    lines = ["*HARDIK MEDITECH — Daily Ops Digest*", f"_{datetime.now(timezone.utc).strftime('%d %b %Y')}_", ""]
    total = sum(len(v) for v in alerts.values())
    if total == 0:
        lines.append("✅ All clear — no critical alerts today.")
        return "\n".join(lines)

    if alerts["cert_expired"]:
        lines.append(f"🔴 *Certificates Expired ({len(alerts['cert_expired'])})*")
        for i in alerts["cert_expired"][:5]:
            lines.append(f"• {i['certificate_name']} — {i['expiry']}")
        lines.append("")
    if alerts["cert_expiring"]:
        lines.append(f"🟡 *Certificates Expiring in 30d ({len(alerts['cert_expiring'])})*")
        for i in alerts["cert_expiring"][:5]:
            lines.append(f"• {i['certificate_name']} — {i['expiry']}")
        lines.append("")
    if alerts.get("pbg_expiring"):
        lines.append(f"🏦 *PBG Expiring in 30d ({len(alerts['pbg_expiring'])})*")
        for i in alerts["pbg_expiring"][:5]:
            lines.append(f"• {i['po_number']} — PBG expiry {i['pbg_expiry']}")
        lines.append("")
    if alerts["delayed_pos"]:
        lines.append(f"⏰ *Delayed POs ({len(alerts['delayed_pos'])})*")
        for i in alerts["delayed_pos"][:5]:
            lines.append(f"• {i['po_number']} — {i.get('product','')} · {i.get('buyer','')}")
        lines.append("")
    if alerts["tender_closing"]:
        lines.append(f"📢 *Tenders Closing in 7d ({len(alerts['tender_closing'])})*")
        for i in alerts["tender_closing"][:5]:
            lines.append(f"• {i['title']} — closes {i['closing_date']}")
        lines.append("")

    return "\n".join(lines)


async def resolve_recipients(db, alerts: dict) -> dict:
    """Owner + Dept Head + responsible persons. Return {emails: [...], phones: [...]}"""
    emails, phones = set(), set()

    # Owner + dept_head — always
    async for u in db.users.find({"role": {"$in": ["admin", "dept_head"]}, "active": True}):
        if u.get("email"):
            emails.add(u["email"].lower())
        if u.get("phone"):
            phones.add(u["phone"])

    # Responsible persons on delayed POs + tender assignees — look them up by name in users
    names = set()
    for po in alerts["delayed_pos"]:
        if po.get("responsible_person"):
            names.add(po["responsible_person"])
    for t in alerts["tender_closing"]:
        if t.get("assigned_to"):
            names.add(t["assigned_to"])

    if names:
        async for u in db.users.find({"name": {"$in": list(names)}, "active": True}):
            if u.get("email"):
                emails.add(u["email"].lower())
            if u.get("phone"):
                phones.add(u["phone"])

    return {"emails": list(emails), "phones": list(phones)}


async def dispatch_daily_digest(db) -> dict:
    alerts = await collect_alerts(db)
    total = sum(len(v) for v in alerts.values())
    recipients = await resolve_recipients(db, alerts)
    html = render_digest_html(alerts)
    wtext = render_digest_whatsapp(alerts)

    email_results = []
    whatsapp_results = []
    for e in recipients["emails"]:
        r = send_email_sendgrid(e, f"HARDIK MEDITECH Daily Digest — {total} alerts", html)
        email_results.append({"to": e, **r})
    for p in recipients["phones"]:
        r = send_whatsapp_text(p, wtext)
        whatsapp_results.append({"to": p, **r})

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_alerts": total,
        "recipients": recipients,
        "email_results": email_results,
        "whatsapp_results": whatsapp_results,
        "alerts": alerts,
    }
    await db.notification_log.insert_one(summary)
    logger.info(f"Daily digest dispatched: {total} alerts to {len(recipients['emails'])} emails, {len(recipients['phones'])} phones")
    return summary
