"""SendGrid email provider for deploy notifications.

Uses the SendGrid v3 Mail Send API directly via requests,
avoiding the heavy sendgrid-python SDK.
When use_bcc is True, recipients are placed in BCC and the TO line
shows to_address (or from_address as fallback).
"""

import logging

import requests

from api.config import SendGridConfig
from api.notifications.send_result import EmailSendResult

logger = logging.getLogger("sentinel.notifications.sendgrid")

_SENDGRID_API_URL = "https://api.sendgrid.com/v3/mail/send"


def send_email(
    config: SendGridConfig,
    recipients: list[str],
    subject: str,
    html_body: str,
    *,
    plain_text: str | None = None,
    use_bcc: bool = True,
    to_address: str = "",
) -> EmailSendResult:
    """Send a multipart HTML + plain email via SendGrid."""
    if not recipients:
        logger.debug("No recipients, skipping SendGrid send")
        return EmailSendResult(success=True, provider="sendgrid")

    visible_to = to_address or config.from_address

    if use_bcc:
        personalization = {
            "to": [{"email": visible_to}],
            "bcc": [{"email": addr} for addr in recipients],
            "subject": subject,
        }
    else:
        personalization = {
            "to": [{"email": addr} for addr in recipients],
            "subject": subject,
        }

    text_value = plain_text if plain_text is not None else subject
    payload = {
        "personalizations": [personalization],
        "from": {
            "email": config.from_address,
            "name": config.from_name,
        },
        "content": [
            {"type": "text/plain", "value": text_value},
            {"type": "text/html", "value": html_body},
        ],
    }

    headers = {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = requests.post(
            _SENDGRID_API_URL, json=payload, headers=headers, timeout=30,
        )

        if resp.status_code in (200, 201, 202):
            message_id = resp.headers.get("X-Message-Id") or resp.headers.get("X-Message-ID")
            logger.info(
                "Email sent via SendGrid to %d recipient(s): %s",
                len(recipients), subject,
            )
            return EmailSendResult(
                success=True,
                provider="sendgrid",
                provider_message_id=message_id,
            )

        error = f"SendGrid API returned {resp.status_code}: {resp.text[:300]}"
        logger.error(error)
        return EmailSendResult(success=False, provider="sendgrid", error_message=error)

    except requests.RequestException as e:
        logger.error("SendGrid request failed: %s", e)
        return EmailSendResult(success=False, provider="sendgrid", error_message=str(e))
