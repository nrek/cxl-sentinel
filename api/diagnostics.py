"""Structured diagnostics for OSS core ingest and notification paths."""

from enum import Enum
import logging
from typing import Any

logger = logging.getLogger("sentinel.diagnostics")


class DiagnosticReason(str, Enum):
    DUPLICATE_EVENT = "duplicate_event"
    NOTIFY_IMMEDIATE = "notify_immediate"
    NO_RECIPIENTS = "no_recipients"
    PROVIDER_DISABLED = "provider_disabled"
    SEND_FAILED = "send_failed"
    SEND_SUCCESS = "send_success"
    DIGEST_EMPTY = "digest_empty"
    DIGEST_WINDOW_NOT_DUE = "digest_window_not_due"
    AUTH_FAILED = "auth_failed"
    VALIDATION_ERROR = "validation_error"
    HEARTBEAT_OK = "heartbeat_ok"


class DiagnosticOperation(str, Enum):
    EVENT_INGEST = "event_ingest"
    HEARTBEAT = "heartbeat"
    NOTIFICATION_DISPATCH = "notification_dispatch"
    DIGEST_TICK = "digest_tick"


def log_diagnostic(
    operation: str,
    outcome: str,
    reason: str | None = None,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit a single-line structured diagnostic. Never pass secrets."""
    parts = [f"operation={operation}", f"outcome={outcome}"]
    if reason:
        parts.append(f"reason={reason}")
    for key in sorted(fields.keys()):
        value = fields[key]
        if value is not None:
            parts.append(f"{key}={value}")
    logger.log(level, "sentinel_diagnostic %s", " ".join(parts))
