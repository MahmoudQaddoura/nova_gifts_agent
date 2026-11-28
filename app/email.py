"""Send the MQL alert email via Resend."""
import requests

from . import config


def send_mql_email(lead):
    if not config.EMAIL_API_KEY or not config.EMAIL_TO:
        print("[email] skipped: EMAIL_API_KEY or EMAIL_TO not configured")
        return None
    subject = (
        f"New MQL: {lead.get('name') or lead.get('handle') or 'Lead'} "
        f"({lead.get('category') or 'no category'})"
    )
    r = requests.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {config.EMAIL_API_KEY}"},
        json={
            "from": config.EMAIL_FROM,
            "to": [config.EMAIL_TO],
            "subject": subject,
            "text": _format_lead(lead),
        },
        timeout=20,
    )
    r.raise_for_status()
    return r.json()


def _format_lead(lead):
    return (
        f"Name: {lead.get('name') or '-'}\n"
        f"Instagram handle: {lead.get('handle') or '-'}\n"
        f"Category: {lead.get('category') or '-'}\n"
        f"Quantity: {lead.get('quantity') or '-'}\n"
        f"Budget: {lead.get('budget') or '-'}\n"
        f"Phone: {lead.get('phone') or '-'}\n"
        f"Status: {lead.get('status') or '-'}\n"
        f"Created: {lead.get('created_at') or '-'}\n"
    )
