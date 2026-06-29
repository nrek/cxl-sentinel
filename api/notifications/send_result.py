"""Email send result returned by notification providers."""

from dataclasses import dataclass


@dataclass
class EmailSendResult:
    success: bool
    provider: str
    provider_message_id: str | None = None
    error_message: str | None = None
