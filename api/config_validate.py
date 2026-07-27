"""Operator-facing config validation (doctor) for self-hosted OSS."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import text

from api.config import ApiConfig, NotificationsConfig


@dataclass
class CheckResult:
    name: str
    ok: bool
    level: str  # "error" | "warning" | "ok"
    message: str


@dataclass
class DoctorReport:
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(c.level == "error" for c in self.checks)

    @property
    def warnings(self) -> list[CheckResult]:
        return [c for c in self.checks if c.level == "warning"]

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "checks": [
                {
                    "name": c.name,
                    "ok": c.ok,
                    "level": c.level,
                    "message": c.message,
                }
                for c in self.checks
            ],
        }


def validate_notifications(config: NotificationsConfig) -> list[CheckResult]:
    checks: list[CheckResult] = []
    smtp_on = config.smtp.enabled
    sg_on = config.sendgrid.enabled

    if not smtp_on and not sg_on:
        checks.append(CheckResult(
            name="email_provider",
            ok=False,
            level="error",
            message="Neither notifications.smtp nor notifications.sendgrid is enabled",
        ))
    else:
        providers = []
        if sg_on:
            providers.append("sendgrid")
        if smtp_on:
            providers.append("smtp")
        checks.append(CheckResult(
            name="email_provider",
            ok=True,
            level="ok",
            message=f"Enabled: {', '.join(providers)}"
            + (" (SendGrid preferred when both on)" if smtp_on and sg_on else ""),
        ))

    if sg_on:
        if not (config.sendgrid.api_key or "").strip():
            checks.append(CheckResult(
                name="sendgrid_api_key",
                ok=False,
                level="error",
                message="sendgrid.enabled but api_key is empty",
            ))
        else:
            checks.append(CheckResult(
                name="sendgrid_api_key",
                ok=True,
                level="ok",
                message="SendGrid api_key is set",
            ))
        if not (config.sendgrid.from_address or "").strip():
            checks.append(CheckResult(
                name="sendgrid_from",
                ok=False,
                level="warning",
                message="sendgrid.from_address is empty",
            ))

    if smtp_on:
        if not (config.smtp.host or "").strip():
            checks.append(CheckResult(
                name="smtp_host",
                ok=False,
                level="error",
                message="smtp.enabled but host is empty",
            ))
        else:
            checks.append(CheckResult(
                name="smtp_host",
                ok=True,
                level="ok",
                message=f"SMTP host {config.smtp.host}:{config.smtp.port}",
            ))
        if not (config.smtp.from_address or "").strip():
            checks.append(CheckResult(
                name="smtp_from",
                ok=False,
                level="warning",
                message="smtp.from_address is empty",
            ))
        if not (config.smtp.username or "").strip() or not (config.smtp.password or "").strip():
            checks.append(CheckResult(
                name="smtp_credentials",
                ok=False,
                level="warning",
                message="smtp username/password incomplete (ok for open relay / local testing)",
            ))

    if not config.rules:
        checks.append(CheckResult(
            name="notification_rules",
            ok=False,
            level="error",
            message="notifications.rules is empty - no digests or [NOTIFY] recipients",
        ))
    else:
        empty_recipients = [
            r.server_id for r in config.rules if not r.recipients
        ]
        if empty_recipients:
            checks.append(CheckResult(
                name="notification_rules",
                ok=False,
                level="warning",
                message=(
                    f"{len(config.rules)} rule(s); "
                    f"{len(empty_recipients)} with no recipients "
                    f"({', '.join(empty_recipients[:5])})"
                ),
            ))
        else:
            checks.append(CheckResult(
                name="notification_rules",
                ok=True,
                level="ok",
                message=f"{len(config.rules)} rule(s) with recipients",
            ))

    return checks


def check_database(database_url: str) -> CheckResult:
    """Ping the configured database. Requires init_engine already called for shared engine,
    or opens a one-shot engine from the URL.
    """
    from sqlalchemy import create_engine

    connect_args = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    try:
        engine = create_engine(database_url, connect_args=connect_args)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return CheckResult(
            name="database",
            ok=True,
            level="ok",
            message=f"Reachable ({_safe_db_label(database_url)})",
        )
    except Exception as exc:
        return CheckResult(
            name="database",
            ok=False,
            level="error",
            message=f"Unreachable: {exc}",
        )


def run_doctor(config: ApiConfig, *, check_db: bool = True) -> DoctorReport:
    report = DoctorReport()
    report.checks.append(CheckResult(
        name="config_loaded",
        ok=True,
        level="ok",
        message="API config loaded",
    ))
    if check_db:
        report.checks.append(check_database(config.database_url))
    report.checks.extend(validate_notifications(config.notifications))
    return report


def _safe_db_label(database_url: str) -> str:
    if database_url.startswith("sqlite"):
        return database_url
    # Hide credentials in postgres://user:pass@host/db
    if "@" in database_url:
        scheme, rest = database_url.split("://", 1) if "://" in database_url else ("", database_url)
        after_at = rest.split("@", 1)[-1]
        return f"{scheme}://***@{after_at}" if scheme else f"***@{after_at}"
    return database_url


def health_checks_payload(
    config: Optional[ApiConfig],
    *,
    version: str,
) -> dict:
    """Deep health payload for authenticated admin/readonly callers."""
    if config is None:
        return {
            "status": "degraded",
            "version": version,
            "ok": False,
            "checks": [
                {
                    "name": "config",
                    "ok": False,
                    "level": "error",
                    "message": "API config not loaded on app.state",
                }
            ],
        }
    report = run_doctor(config, check_db=True)
    status = "healthy" if report.ok else "degraded"
    return {
        "status": status,
        "version": version,
        "ok": report.ok,
        "checks": report.to_dict()["checks"],
    }
