"""Redact sensitive keys from mappings used in email templates and logs."""

import re

_SENSITIVE_KEY = re.compile(
    r"(api[_-]?key|secret|password|token|authorization|jwt|bearer|credential)",
    re.IGNORECASE,
)


def redact_sensitive_mapping(data: dict[str, str]) -> dict[str, str]:
    """Return a copy with sensitive-looking keys replaced by ``[redacted]``."""
    redacted: dict[str, str] = {}
    for key, value in data.items():
        if _SENSITIVE_KEY.search(str(key)):
            redacted[str(key)] = "[redacted]"
        else:
            redacted[str(key)] = str(value)
    return redacted


def redact_sensitive_json(value: object) -> object:
    """Recursively redact sensitive keys in dict/list JSON-like structures."""
    if isinstance(value, dict):
        return {
            str(key): (
                "[redacted]"
                if _SENSITIVE_KEY.search(str(key))
                else redact_sensitive_json(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive_json(item) for item in value]
    return value
