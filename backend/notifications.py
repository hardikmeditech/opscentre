"""Notification providers — SendGrid (email) + Twilio (SMS & WhatsApp).

Providers are optional. If env vars are not configured, calls no-op with a
log line so the platform still runs. All send() functions return a dict:
    {"ok": bool, "provider": "...", "info": "..."}
"""
import os
import json
import logging
from typing import Optional

logger = logging.getLogger("hm-ops.notifications")


def _is_configured(*keys) -> bool:
    return all(os.environ.get(k) for k in keys)


def _get_twilio_client():
    from twilio.rest import Client
    return Client(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"])


# --------------------------- SendGrid (email) ---------------------------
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


# --------------------------- Twilio SMS ---------------------------
def send_sms(to_phone: str, body: str) -> dict:
    if not _is_configured("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_SMS_FROM"):
        logger.info(f"[sms:disabled] would send to {to_phone} body={body[:60]!r}...")
        return {"ok": False, "provider": "twilio-sms", "info": "not_configured"}
    try:
        client = _get_twilio_client()
        msg = client.messages.create(
            body=body[:1600],
            from_=os.environ["TWILIO_SMS_FROM"],
            to=to_phone,
        )
        return {"ok": True, "provider": "twilio-sms", "info": f"sid={msg.sid} status={msg.status}"}
    except Exception as e:
        logger.exception("Twilio SMS failed")
        return {"ok": False, "provider": "twilio-sms", "info": str(e)}


# --------------------------- Twilio WhatsApp ---------------------------
def send_whatsapp_text(to_phone: str, body: str) -> dict:
    """Send free-form WhatsApp text (only works within 24h customer window)."""
    if not _is_configured("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM"):
        logger.info(f"[whatsapp:disabled] would send to {to_phone} body={body[:60]!r}...")
        return {"ok": False, "provider": "twilio-whatsapp", "info": "not_configured"}
    try:
        client = _get_twilio_client()
        # Ensure both from and to have whatsapp: prefix
        from_num = os.environ["TWILIO_WHATSAPP_FROM"]
        if not from_num.startswith("whatsapp:"):
            from_num = f"whatsapp:{from_num}"
        to_num = to_phone if to_phone.startswith("whatsapp:") else f"whatsapp:{to_phone}"
        msg = client.messages.create(
            body=body[:4000],
            from_=from_num,
            to=to_num,
        )
        return {"ok": True, "provider": "twilio-whatsapp", "info": f"sid={msg.sid} status={msg.status}"}
    except Exception as e:
        logger.exception("Twilio WhatsApp send failed")
        return {"ok": False, "provider": "twilio-whatsapp", "info": str(e)}


def send_whatsapp_template(to_phone: str, content_sid: Optional[str] = None,
                           content_variables: Optional[dict] = None) -> dict:
    """Send a Twilio-approved WhatsApp template (Content template).

    content_sid: 'HXxxxxxxxxx' — from Twilio Console → Content Editor.
    Falls back to TWILIO_WHATSAPP_CONTENT_SID env var if not supplied.
    """
    if not _is_configured("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM"):
        return {"ok": False, "provider": "twilio-whatsapp", "info": "not_configured"}
    csid = content_sid or os.environ.get("TWILIO_WHATSAPP_CONTENT_SID")
    if not csid:
        return {"ok": False, "provider": "twilio-whatsapp", "info": "no_content_sid"}
    try:
        client = _get_twilio_client()
        from_num = os.environ["TWILIO_WHATSAPP_FROM"]
        if not from_num.startswith("whatsapp:"):
            from_num = f"whatsapp:{from_num}"
        to_num = to_phone if to_phone.startswith("whatsapp:") else f"whatsapp:{to_phone}"
        msg = client.messages.create(
            content_sid=csid,
            content_variables=json.dumps(content_variables or {}),
            from_=from_num,
            to=to_num,
        )
        return {"ok": True, "provider": "twilio-whatsapp", "info": f"sid={msg.sid} status={msg.status}"}
    except Exception as e:
        logger.exception("Twilio WhatsApp template send failed")
        return {"ok": False, "provider": "twilio-whatsapp", "info": str(e)}


# --------------------------- Provider status ---------------------------
def provider_status() -> dict:
    return {
        "email": {
            "configured": _is_configured("SENDGRID_API_KEY", "SENDGRID_SENDER"),
            "sender": os.environ.get("SENDGRID_SENDER") or None,
            "provider": "SendGrid",
        },
        "sms": {
            "configured": _is_configured("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_SMS_FROM"),
            "from": os.environ.get("TWILIO_SMS_FROM") or None,
            "provider": "Twilio",
        },
        "whatsapp": {
            "configured": _is_configured("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM"),
            "from": os.environ.get("TWILIO_WHATSAPP_FROM") or None,
            "provider": "Twilio",
            "content_sid": os.environ.get("TWILIO_WHATSAPP_CONTENT_SID") or None,
        },
    }
