"""Notification providers — SendGrid (email) + Meta WhatsApp Cloud API.

Both providers are optional. If env vars are not configured, calls no-op with a
log line so the platform still runs. All send() functions return a dict:
    {"ok": bool, "provider": "...", "info": "..."}
"""
import os
import logging
import asyncio
from typing import Optional, List
import requests

logger = logging.getLogger("hm-ops.notifications")


def _is_configured(*keys) -> bool:
    return all(os.environ.get(k) for k in keys)


# --------------------------- SendGrid ---------------------------
def send_email_sendgrid(to: str, subject: str, html: str, plain: Optional[str] = None) -> dict:
    if not _is_configured("SENDGRID_API_KEY", "SENDGRID_SENDER"):
        logger.info(f"[email:disabled] would send to {to} subject={subject!r}")
        return {"ok": False, "provider": "sendgrid", "info": "not_configured"}
    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail

        message = Mail(
            from_email=os.environ["SENDGRID_SENDER"],
            to_emails=to,
            subject=subject,
            html_content=html,
            plain_text_content=plain or "",
        )
        sg = SendGridAPIClient(os.environ["SENDGRID_API_KEY"])
        resp = sg.send(message)
        ok = 200 <= resp.status_code < 300
        return {"ok": ok, "provider": "sendgrid", "info": f"status={resp.status_code}"}
    except Exception as e:
        logger.exception("SendGrid failed")
        return {"ok": False, "provider": "sendgrid", "info": str(e)}


# --------------------------- Meta WhatsApp Cloud API ---------------------------
def send_whatsapp_text(to_phone: str, body: str) -> dict:
    """Send a plain text message (only works within 24h customer window)."""
    if not _is_configured("WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN"):
        logger.info(f"[whatsapp:disabled] would send to {to_phone} body={body[:60]!r}...")
        return {"ok": False, "provider": "whatsapp", "info": "not_configured"}
    try:
        version = os.environ.get("WHATSAPP_GRAPH_VERSION", "v21.0")
        pnid = os.environ["WHATSAPP_PHONE_NUMBER_ID"]
        token = os.environ["WHATSAPP_ACCESS_TOKEN"]
        url = f"https://graph.facebook.com/{version}/{pnid}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "text",
            "text": {"body": body[:4000]},
        }
        resp = requests.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=15,
        )
        ok = 200 <= resp.status_code < 300
        return {"ok": ok, "provider": "whatsapp", "info": f"status={resp.status_code} body={resp.text[:200]}"}
    except Exception as e:
        logger.exception("WhatsApp send failed")
        return {"ok": False, "provider": "whatsapp", "info": str(e)}


def send_whatsapp_template(to_phone: str, template_name: str, language_code: str = "en_US") -> dict:
    if not _is_configured("WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN"):
        return {"ok": False, "provider": "whatsapp", "info": "not_configured"}
    try:
        version = os.environ.get("WHATSAPP_GRAPH_VERSION", "v21.0")
        pnid = os.environ["WHATSAPP_PHONE_NUMBER_ID"]
        token = os.environ["WHATSAPP_ACCESS_TOKEN"]
        url = f"https://graph.facebook.com/{version}/{pnid}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone,
            "type": "template",
            "template": {"name": template_name, "language": {"code": language_code}},
        }
        resp = requests.post(
            url,
            json=payload,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=15,
        )
        ok = 200 <= resp.status_code < 300
        return {"ok": ok, "provider": "whatsapp", "info": f"status={resp.status_code} body={resp.text[:200]}"}
    except Exception as e:
        return {"ok": False, "provider": "whatsapp", "info": str(e)}


def provider_status() -> dict:
    return {
        "email": {
            "configured": _is_configured("SENDGRID_API_KEY", "SENDGRID_SENDER"),
            "sender": os.environ.get("SENDGRID_SENDER") or None,
        },
        "whatsapp": {
            "configured": _is_configured("WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN"),
            "phone_number_id": os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or None,
        },
    }
