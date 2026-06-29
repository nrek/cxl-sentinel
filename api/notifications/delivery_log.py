"""Persist notification send outcomes for operator visibility."""

import logging

from api.database import get_session
from api.models import NotificationDelivery

logger = logging.getLogger("sentinel.notifications.delivery_log")


def record_delivery(
    *,
    notification_type: str,
    server_id: str,
    environment: str,
    subject: str,
    recipient_count: int,
    status: str,
    provider: str,
    provider_message_id: str | None = None,
    error_message: str | None = None,
    repo_alias: str | None = None,
) -> None:
    """Best-effort delivery log write; never raises to callers."""
    session_gen = get_session()
    session = next(session_gen)
    try:
        row = NotificationDelivery(
            notification_type=notification_type,
            server_id=server_id,
            environment=environment,
            repo_alias=repo_alias,
            subject=subject[:512],
            recipient_count=recipient_count,
            status=status,
            provider=provider,
            provider_message_id=(provider_message_id or "")[:256] or None,
            error_message=(error_message or "")[:2000] or None,
        )
        session.add(row)
        session.commit()
    except Exception:
        logger.exception("Failed to record notification delivery")
        session.rollback()
    finally:
        session.close()
        try:
            session_gen.close()
        except Exception:
            pass
