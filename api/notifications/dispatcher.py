"""Notification dispatcher -- routes deploy events to configured email providers.

Matches deploy events against notification rules to determine recipients,
renders the HTML email, and sends via the active provider (SMTP or SendGrid).
"""

import logging
from fnmatch import fnmatch
from typing import Optional

from api.config import NotificationsConfig, ServerNotificationRule
from api.diagnostics import DiagnosticOperation, DiagnosticReason, log_diagnostic
from api.notifications.delivery_log import record_delivery
from api.notifications.labels import resolve_environment_display_label
from api.notifications.plain_text import render_deploy_plain_text, render_digest_plain_text
from api.notifications.redact import redact_sensitive_json, redact_sensitive_mapping
from api.notifications.renderer import render_deploy_email, render_digest_email
from api.notifications.send_result import EmailSendResult
from api.notifications.template_strings import render_template_string, wrap_body_template_html
from api.notifications import smtp_provider, sendgrid_provider

logger = logging.getLogger("sentinel.notifications.dispatcher")


def dispatch_immediate_notification(
    config: NotificationsConfig,
    repo_alias: str,
    server_id: str,
    environment: str,
    commit_hash: str,
    commit_message: Optional[str],
    commit_author: Optional[str],
    files_changed: int,
    commit_count: int,
    contributors: list[str],
    branch: str,
    detected_at: str,
    previous_commit_hash: Optional[str],
) -> None:
    """Send an immediate [NOTIFY] email for a single deploy event.

    Fire-and-forget: failures are logged but do not raise.
    """
    if not config.smtp.enabled and not config.sendgrid.enabled:
        log_diagnostic(
            DiagnosticOperation.NOTIFICATION_DISPATCH,
            "skipped",
            DiagnosticReason.PROVIDER_DISABLED,
            notification_type="immediate",
            server_id=server_id,
            environment=environment,
            repo_alias=repo_alias,
        )
        return

    recipients = _resolve_recipients(config.rules, server_id, environment)
    if not recipients:
        log_diagnostic(
            DiagnosticOperation.NOTIFICATION_DISPATCH,
            "skipped",
            DiagnosticReason.NO_RECIPIENTS,
            notification_type="immediate",
            server_id=server_id,
            environment=environment,
            repo_alias=repo_alias,
        )
        return

    rule = _find_matching_rule(config.rules, server_id, environment)
    env_label = resolve_environment_display_label(environment, config.environment_labels)
    variables = redact_sensitive_mapping(_deploy_template_variables(
        repo_alias=repo_alias,
        server_id=server_id,
        environment=environment,
        environment_label=env_label,
        commit_hash=commit_hash,
        commit_message=commit_message or "",
        commit_author=commit_author or "",
        files_changed=files_changed,
        commit_count=commit_count,
        contributors=contributors or [],
        branch=branch,
        detected_at=detected_at,
        server_alias=(rule.server_alias if rule and rule.server_alias else server_id),
    ))

    try:
        subject, html_body = _render_immediate_email(
            config=config,
            rule=rule,
            variables=variables,
            repo_alias=repo_alias,
            server_id=server_id,
            environment=environment,
            environment_label=env_label,
            commit_hash=commit_hash,
            commit_message=commit_message,
            commit_author=commit_author,
            files_changed=files_changed,
            commit_count=commit_count,
            contributors=contributors or [],
            branch=branch,
            detected_at=detected_at,
            previous_commit_hash=previous_commit_hash,
        )
        plain_text = render_deploy_plain_text(
            repo_alias=repo_alias,
            server_id=server_id,
            environment_label=env_label,
            commit_hash=commit_hash,
            commit_message=commit_message or "",
            commit_author=commit_author or "",
            files_changed=files_changed,
            commit_count=commit_count,
            contributors=contributors or [],
            branch=branch,
            detected_at=detected_at,
        )
    except Exception:
        logger.exception("Failed to render deploy notification email")
        return

    _send_and_log(
        config=config,
        recipients=recipients,
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        label=f"[NOTIFY] {repo_alias}@{server_id}/{environment}",
        notification_type="immediate",
        server_id=server_id,
        environment=environment,
        repo_alias=repo_alias,
    )


def dispatch_digest(
    config: NotificationsConfig,
    rule: ServerNotificationRule,
    environment: str,
    events: list[dict],
) -> bool:
    """Render and send a digest email for a batch of deploy events.

    Returns True if the email was sent successfully.
    """
    if not config.smtp.enabled and not config.sendgrid.enabled:
        return False

    if not rule.recipients:
        return False

    server_alias = rule.server_alias or rule.server_id
    env_label = resolve_environment_display_label(environment, config.environment_labels)
    safe_events = [redact_sensitive_json(ev) if isinstance(ev, dict) else ev for ev in events]
    total_events = len(safe_events)
    total_files = sum(ev.get("files_changed", 0) for ev in safe_events if isinstance(ev, dict))
    total_commits = sum(ev.get("commit_count", 1) for ev in safe_events if isinstance(ev, dict))

    variables = redact_sensitive_mapping({
        "server_alias": server_alias,
        "server_id": rule.server_id,
        "environment": environment,
        "environment_label": env_label,
        "total_events": str(total_events),
        "total_files": str(total_files),
        "total_commits": str(total_commits),
    })

    try:
        subject, html_body = _render_digest_email(
            config=config,
            rule=rule,
            variables=variables,
            server_alias=server_alias,
            server_id=rule.server_id,
            environment=environment,
            environment_label=env_label,
            events=safe_events,
        )
        plain_text = render_digest_plain_text(
            server_alias=server_alias,
            server_id=rule.server_id,
            environment_label=env_label,
            events=safe_events,
        )
    except Exception:
        logger.exception("Failed to render digest email for %s/%s", rule.server_id, environment)
        return False

    return _send_and_log(
        config=config,
        recipients=list(rule.recipients),
        subject=subject,
        html_body=html_body,
        plain_text=plain_text,
        label=f"digest {rule.server_id}/{environment}",
        notification_type="digest",
        server_id=rule.server_id,
        environment=environment,
        repo_alias=None,
    )


def _render_immediate_email(
    *,
    config: NotificationsConfig,
    rule: ServerNotificationRule | None,
    variables: dict[str, str],
    repo_alias: str,
    server_id: str,
    environment: str,
    environment_label: str,
    commit_hash: str,
    commit_message: Optional[str],
    commit_author: Optional[str],
    files_changed: int,
    commit_count: int,
    contributors: list[str],
    branch: str,
    detected_at: str,
    previous_commit_hash: Optional[str],
) -> tuple[str, str]:
    if rule and rule.body_template.strip():
        body = render_template_string(rule.body_template.strip(), variables)
        html_body = wrap_body_template_html(body)
    else:
        _, html_body = render_deploy_email(
            repo_alias=repo_alias,
            server_id=server_id,
            environment=environment,
            environment_label=environment_label,
            commit_hash=commit_hash,
            commit_message=commit_message or "",
            commit_author=commit_author or "",
            files_changed=files_changed,
            commit_count=commit_count,
            contributors=contributors,
            branch=branch,
            detected_at=detected_at,
            previous_commit_hash=previous_commit_hash,
            branding=config.branding,
        )

    if rule and rule.subject_template.strip():
        subject = render_template_string(rule.subject_template.strip(), variables)
    else:
        subject, _ = render_deploy_email(
            repo_alias=repo_alias,
            server_id=server_id,
            environment=environment,
            environment_label=environment_label,
            commit_hash=commit_hash,
            commit_message=commit_message or "",
            commit_author=commit_author or "",
            files_changed=files_changed,
            commit_count=commit_count,
            contributors=contributors,
            branch=branch,
            detected_at=detected_at,
            previous_commit_hash=previous_commit_hash,
            branding=config.branding,
        )

    return subject, html_body


def _render_digest_email(
    *,
    config: NotificationsConfig,
    rule: ServerNotificationRule,
    variables: dict[str, str],
    server_alias: str,
    server_id: str,
    environment: str,
    environment_label: str,
    events: list[dict],
) -> tuple[str, str]:
    if rule.body_template.strip():
        body = render_template_string(rule.body_template.strip(), variables)
        html_body = wrap_body_template_html(body)
    else:
        _, html_body = render_digest_email(
            server_alias=server_alias,
            server_id=server_id,
            environment=environment,
            environment_label=environment_label,
            events=events,
            branding=config.branding,
        )

    if rule.subject_template.strip():
        subject = render_template_string(rule.subject_template.strip(), variables)
    else:
        subject, _ = render_digest_email(
            server_alias=server_alias,
            server_id=server_id,
            environment=environment,
            environment_label=environment_label,
            events=events,
            branding=config.branding,
        )

    return subject, html_body


def _deploy_template_variables(
    *,
    repo_alias: str,
    server_id: str,
    environment: str,
    environment_label: str,
    commit_hash: str,
    commit_message: str,
    commit_author: str,
    files_changed: int,
    commit_count: int,
    contributors: list[str],
    branch: str,
    detected_at: str,
    server_alias: str,
) -> dict[str, str]:
    contributors_display = ", ".join(contributors) if contributors else commit_author
    return {
        "repo_alias": repo_alias,
        "project_name": repo_alias,
        "server_id": server_id,
        "server_alias": server_alias,
        "environment": environment,
        "environment_label": environment_label,
        "commit_hash": commit_hash,
        "commit_hash_short": commit_hash[:12],
        "commit_message": commit_message,
        "commit_author": commit_author,
        "files_changed": str(files_changed),
        "commit_count": str(commit_count),
        "contributors": contributors_display,
        "branch": branch,
        "detected_at": detected_at,
    }


def _send_and_log(
    *,
    config: NotificationsConfig,
    recipients: list[str],
    subject: str,
    html_body: str,
    plain_text: str,
    label: str,
    notification_type: str,
    server_id: str,
    environment: str,
    repo_alias: str | None,
) -> bool:
    result = _send(config, recipients, subject, html_body, plain_text=plain_text, label=label)

    record_delivery(
        notification_type=notification_type,
        server_id=server_id,
        environment=environment,
        repo_alias=repo_alias,
        subject=subject,
        recipient_count=len(recipients),
        status="sent" if result.success else "failed",
        provider=result.provider,
        provider_message_id=result.provider_message_id,
        error_message=result.error_message,
    )

    log_diagnostic(
        DiagnosticOperation.NOTIFICATION_DISPATCH,
        "success" if result.success else "failed",
        DiagnosticReason.SEND_SUCCESS if result.success else DiagnosticReason.SEND_FAILED,
        notification_type=notification_type,
        server_id=server_id,
        environment=environment,
        repo_alias=repo_alias,
        recipient_count=len(recipients),
        provider=result.provider,
    )

    return result.success


def _send(
    config: NotificationsConfig,
    recipients: list[str],
    subject: str,
    html_body: str,
    *,
    plain_text: str,
    label: str,
) -> EmailSendResult:
    use_bcc = config.use_bcc
    to_address = config.to_address or ""

    if config.sendgrid.enabled:
        result = sendgrid_provider.send_email(
            config.sendgrid, recipients, subject, html_body,
            plain_text=plain_text,
            use_bcc=use_bcc, to_address=to_address,
        )
    elif config.smtp.enabled:
        result = smtp_provider.send_email(
            config.smtp, recipients, subject, html_body,
            plain_text=plain_text,
            use_bcc=use_bcc, to_address=to_address,
        )
    else:
        return EmailSendResult(success=False, provider="none", error_message="No provider enabled")

    if result.success:
        logger.info("Notification sent (%s) to %d recipient(s)", label, len(recipients))
    else:
        logger.warning("Notification failed (%s) — recipients: %s", label, ", ".join(recipients))
    return result


def _resolve_recipients(
    rules: list[ServerNotificationRule],
    server_id: str,
    environment: str,
) -> list[str]:
    """Collect unique recipients from all matching rules."""
    recipients = set()

    for rule in rules:
        if environment not in rule.environments:
            continue
        if not _matches(rule.server_id, server_id):
            continue
        recipients.update(rule.recipients)

    return sorted(recipients)


def _find_matching_rule(
    rules: list[ServerNotificationRule],
    server_id: str,
    environment: str,
) -> ServerNotificationRule | None:
    """First matching rule in config order (used for template overrides)."""
    for rule in rules:
        if environment not in rule.environments:
            continue
        if _matches(rule.server_id, server_id):
            return rule
    return None


def _matches(pattern: str, value: str) -> bool:
    """Check if a value matches a pattern. '*' matches everything."""
    if pattern == "*":
        return True
    return fnmatch(value.lower(), pattern.lower())
