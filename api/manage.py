"""CLI management tool for the Sentinel API.

Commands:
    init-db           Create all database tables (clean slate: drops existing tables first)
    create-token      Generate a new API token
    list-tokens       Show all registered tokens
    revoke-token      Deactivate a token by name
    test-email        Dry-run or send a sample deploy notification HTML email
    list-deliveries   Show recent notification send outcomes (sent/failed)
    print-install     Print agent.yaml + curl example for a new agent token
    doctor            Validate config, DB reachability, and notification setup
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.auth import generate_token, hash_token
from api.config import load_api_config
from api.config_validate import run_doctor
from api.database import init_engine, get_engine, get_session
from api.install_snippets import build_install_snippets
from api.models import ApiToken, Base, NotificationDelivery
from api.notifications import sendgrid_provider, smtp_provider
from api.notifications.renderer import render_deploy_email


def _get_config_path() -> str:
    return os.environ.get("SENTINEL_CONFIG", "api/config.yaml")


def _init_db(engine):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def cmd_init_db(args):
    config = load_api_config(_get_config_path())
    init_engine(config.database_url)
    engine = get_engine()
    _init_db(engine)
    print(f"Database initialized (clean slate): {config.database_url}")

    if config.tokens:
        session_gen = get_session()
        session = next(session_gen)
        try:
            seeded = 0
            for entry in config.tokens:
                existing = session.query(ApiToken).filter(ApiToken.name == entry.name).first()
                if existing:
                    continue
                token_record = ApiToken(
                    name=entry.name,
                    token_hash=hash_token(entry.token),
                    role="admin" if entry.name == "admin" else "agent",
                    is_active=True,
                )
                session.add(token_record)
                seeded += 1
            session.commit()
            if seeded:
                print(f"Seeded {seeded} token(s) from config file")
        finally:
            session.close()


def cmd_create_token(args):
    config = load_api_config(_get_config_path())
    init_engine(config.database_url)
    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    session_gen = get_session()
    session = next(session_gen)
    try:
        existing = session.query(ApiToken).filter(ApiToken.name == args.name).first()
        if existing:
            print(f"Error: Token with name '{args.name}' already exists", file=sys.stderr)
            sys.exit(1)

        plaintext = generate_token()
        record = ApiToken(
            name=args.name,
            token_hash=hash_token(plaintext),
            role=args.role,
            is_active=True,
        )
        session.add(record)
        session.commit()

        print(f"Token created for '{args.name}' (role: {args.role})")
        print(f"Token: {plaintext}")
        print("Store this token securely -- it cannot be retrieved again.")
        if args.role == "agent":
            print(
                "Tip: print an agent.yaml snippet with:\n"
                f"  python api/manage.py print-install --token {plaintext} "
                f"--api-url https://sentinel.example.com/api/v1 "
                f"--repo-alias my-app --environment production --server-id {args.name}"
            )
    finally:
        session.close()


def cmd_list_tokens(args):
    config = load_api_config(_get_config_path())
    init_engine(config.database_url)

    session_gen = get_session()
    session = next(session_gen)
    try:
        tokens = session.query(ApiToken).order_by(ApiToken.created_at).all()
        if not tokens:
            print("No tokens found")
            return

        print(f"{'Name':<24} {'Role':<12} {'Active':<8} {'Created'}")
        print("-" * 72)
        for t in tokens:
            active_str = "yes" if t.is_active else "NO"
            created = t.created_at.strftime("%Y-%m-%d %H:%M") if t.created_at else "unknown"
            print(f"{t.name:<24} {t.role:<12} {active_str:<8} {created}")
    finally:
        session.close()


def cmd_revoke_token(args):
    config = load_api_config(_get_config_path())
    init_engine(config.database_url)

    session_gen = get_session()
    session = next(session_gen)
    try:
        record = session.query(ApiToken).filter(ApiToken.name == args.name).first()
        if not record:
            print(f"Error: No token found with name '{args.name}'", file=sys.stderr)
            sys.exit(1)

        record.is_active = False
        session.commit()
        print(f"Token '{args.name}' has been revoked")
    finally:
        session.close()


def cmd_test_email(args):
    """Render a sample deploy email; optionally send to one address."""
    config = load_api_config(_get_config_path())
    n = config.notifications

    commit_hash = "a" * 40
    subject, html_body = render_deploy_email(
        repo_alias=args.repo_alias,
        server_id=args.server,
        environment=args.environment,
        commit_hash=commit_hash,
        commit_message=args.message,
        commit_author=args.author,
        files_changed=args.files,
        commit_count=args.commits,
        contributors=(
            [e.strip() for e in args.contributor.split(",") if e.strip()]
            if args.contributor
            else ["dev@example.com"]
        ),
        branch=args.branch,
        detected_at=args.detected_at,
        previous_commit_hash=None,
        branding=n.branding,
    )

    if args.dry_run:
        print(subject)
        print("-" * 72)
        print(html_body)
        print("-" * 72, file=sys.stderr)
        print("Dry-run: no email sent. Omit --dry-run and use --to you@example.com to send.", file=sys.stderr)
        return

    if not args.to:
        print(
            "Specify --to you@example.com to send, or --dry-run to print HTML only.",
            file=sys.stderr,
        )
        sys.exit(1)

    if not n.smtp.enabled and not n.sendgrid.enabled:
        print(
            "Enable notifications.smtp or notifications.sendgrid in config to send email.",
            file=sys.stderr,
        )
        sys.exit(1)

    recipients = [args.to.strip()]
    if n.sendgrid.enabled:
        result = sendgrid_provider.send_email(
            n.sendgrid, recipients, subject, html_body,
            use_bcc=n.use_bcc, to_address=n.to_address,
        )
    else:
        result = smtp_provider.send_email(
            n.smtp, recipients, subject, html_body,
            use_bcc=n.use_bcc, to_address=n.to_address,
        )

    if result.success:
        print(f"Test email sent to {args.to}")
    else:
        print("Send failed — check API logs and SMTP/SendGrid settings.", file=sys.stderr)
        sys.exit(1)


def cmd_list_deliveries(args):
    config = load_api_config(_get_config_path())
    init_engine(config.database_url)
    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    session_gen = get_session()
    session = next(session_gen)
    try:
        query = session.query(NotificationDelivery).order_by(
            NotificationDelivery.created_at.desc()
        )
        if args.status:
            query = query.filter(NotificationDelivery.status == args.status)
        rows = query.limit(args.limit).all()
        if not rows:
            print("No notification deliveries recorded")
            return

        print(
            f"{'ID':<6} {'Type':<10} {'Status':<8} {'Provider':<10} "
            f"{'Server':<16} {'Env':<12} {'Recipients':<12} Subject"
        )
        print("-" * 120)
        for row in rows:
            subject = (row.subject or "")[:48]
            print(
                f"{row.id:<6} {row.notification_type:<10} {row.status:<8} "
                f"{row.provider:<10} {row.server_id:<16} {row.environment:<12} "
                f"{row.recipient_count:<12} {subject}"
            )
            if row.provider_message_id:
                print(f"       message_id={row.provider_message_id}")
            if row.error_message:
                print(f"       error={row.error_message[:200]}")
    finally:
        session.close()


def cmd_print_install(args):
    snippets = build_install_snippets(
        api_url=args.api_url,
        token=args.token,
        repo_alias=args.repo_alias,
        environment=args.environment,
        server_id=args.server_id,
        repo_path=args.repo_path,
        branch=args.branch,
    )
    print("# Suggested agent.yaml")
    print(snippets["agent_yaml"])
    print("# Curl smoke test (POST /events)")
    print(snippets["curl_example"])


def cmd_doctor(args):
    config = load_api_config(_get_config_path())
    report = run_doctor(config, check_db=not args.skip_db)
    for check in report.checks:
        mark = {"ok": "OK", "warning": "WARN", "error": "FAIL"}[check.level]
        print(f"[{mark:<4}] {check.name}: {check.message}")
    if report.ok:
        print("Doctor: configuration looks usable.")
        return
    print("Doctor: fix FAIL items above before relying on email delivery.", file=sys.stderr)
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="CXL Sentinel API Management")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-db", help="Drop and recreate all database tables (clean slate)")

    create_parser = subparsers.add_parser("create-token", help="Generate a new API token")
    create_parser.add_argument("--name", required=True, help="Unique name for the token (e.g., server hostname)")
    create_parser.add_argument("--role", choices=["agent", "admin", "readonly"], default="agent", help="Token role")

    subparsers.add_parser("list-tokens", help="List all registered tokens")

    revoke_parser = subparsers.add_parser("revoke-token", help="Revoke (deactivate) a token")
    revoke_parser.add_argument("--name", required=True, help="Name of the token to revoke")

    test_parser = subparsers.add_parser(
        "test-email",
        help="Render sample deploy notification email; --dry-run prints HTML, --to sends one message",
    )
    test_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print subject + HTML to stdout; do not send mail",
    )
    test_parser.add_argument(
        "--to",
        metavar="EMAIL",
        help="Send test email only to this address (uses active SMTP or SendGrid)",
    )
    test_parser.add_argument("--repo-alias", default="my-web-app", dest="repo_alias", help="Sample repo alias")
    test_parser.add_argument("--server", default="prod-web-01", help="Sample server_id")
    test_parser.add_argument(
        "--environment",
        choices=["production", "staging"],
        default="staging",
        help="Sample environment",
    )
    test_parser.add_argument("--message", default="Sample deploy — notification test", help="Sample commit message")
    test_parser.add_argument("--author", default="dev@example.com", help="Sample commit author")
    test_parser.add_argument("--files", type=int, default=12, help="Sample files_changed count")
    test_parser.add_argument("--commits", type=int, default=3, help="Sample commit_count")
    test_parser.add_argument(
        "--contributor",
        default="",
        help="Comma-separated contributor emails (default: dev@example.com)",
    )
    test_parser.add_argument("--branch", default="main", help="Sample branch name")
    test_parser.add_argument(
        "--detected-at",
        default="2026-04-12 18:00:00 UTC",
        dest="detected_at",
        help="Sample detected_at line",
    )

    deliveries_parser = subparsers.add_parser(
        "list-deliveries",
        help="Show recent notification send outcomes (sent/failed)",
    )
    deliveries_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Max rows to show (default: 20)",
    )
    deliveries_parser.add_argument(
        "--status",
        choices=["sent", "failed"],
        help="Filter by delivery status",
    )

    install_parser = subparsers.add_parser(
        "print-install",
        help="Print agent.yaml + curl example for onboarding a monitored host",
    )
    install_parser.add_argument("--api-url", required=True, help="Central API base, e.g. https://host/api/v1")
    install_parser.add_argument("--token", required=True, help="Agent bearer token (plaintext)")
    install_parser.add_argument("--repo-alias", required=True, dest="repo_alias", help="Primary repo alias")
    install_parser.add_argument(
        "--environment",
        choices=["production", "staging"],
        default="production",
        help="Agent environment",
    )
    install_parser.add_argument("--server-id", dest="server_id", help="server_id (default derived from environment)")
    install_parser.add_argument("--repo-path", default="/var/www/my-app", dest="repo_path", help="Absolute path to repo")
    install_parser.add_argument("--branch", default="main", help="Tracked branch")

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Validate config.yaml, database reachability, and notification setup",
    )
    doctor_parser.add_argument(
        "--skip-db",
        action="store_true",
        help="Skip database connectivity check",
    )

    args = parser.parse_args()

    commands = {
        "init-db": cmd_init_db,
        "create-token": cmd_create_token,
        "list-tokens": cmd_list_tokens,
        "revoke-token": cmd_revoke_token,
        "test-email": cmd_test_email,
        "list-deliveries": cmd_list_deliveries,
        "print-install": cmd_print_install,
        "doctor": cmd_doctor,
    }

    try:
        commands[args.command](args)
    except (FileNotFoundError, ValueError) as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
