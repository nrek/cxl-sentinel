"""Tests for OSS notification port features (labels, templates, plain text, delivery log)."""

from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.config import BrandingConfig, NotificationsConfig, ServerNotificationRule
from api.models import Base, NotificationDelivery
from api.notifications.delivery_log import record_delivery
from api.notifications.dispatcher import _find_matching_rule, _resolve_recipients
from api.notifications.labels import resolve_environment_display_label
from api.notifications.plain_text import render_deploy_plain_text, render_digest_plain_text
from api.notifications.renderer import render_deploy_email
from api.notifications.template_strings import render_template_string, wrap_body_template_html


class TestEnvironmentLabels:
    def test_configured_label(self):
        assert resolve_environment_display_label(
            "production",
            {"production": "Production EU"},
        ) == "Production EU"

    def test_fallback_title_case(self):
        assert resolve_environment_display_label("staging", {}) == "Staging"


class TestTemplateStrings:
    def test_substitution(self):
        result = render_template_string(
            "[{{environment_label}}] {{repo_alias}} — {{commit_hash_short}}",
            {
                "environment_label": "Production EU",
                "repo_alias": "frontend",
                "commit_hash_short": "abc123",
            },
        )
        assert result == "[Production EU] frontend — abc123"

    def test_wrap_body_html_escapes(self):
        html = wrap_body_template_html("Line 1\n<script>alert(1)</script>")
        assert "<script>" not in html
        assert "Line 1" in html


class TestPlainText:
    def test_deploy_plain_text_includes_summary(self):
        body = render_deploy_plain_text(
            repo_alias="api",
            server_id="web-01",
            environment_label="Production EU",
            commit_hash="a" * 40,
            commit_message="Fix login",
            commit_author="dev@example.com",
            files_changed=5,
            commit_count=2,
            contributors=["a@x.com", "b@x.com"],
            branch="main",
            detected_at="2026-06-29 12:00 UTC",
        )
        assert "Production EU" in body
        assert "Fix login" in body
        assert "5" in body

    def test_digest_plain_text_lists_events(self):
        body = render_digest_plain_text(
            server_alias="Acme Web",
            server_id="acme-web",
            environment_label="Staging",
            events=[
                {
                    "repo_alias": "api",
                    "commit_message": "Deploy fix",
                    "commit_author": "dev@example.com",
                    "commit_hash": "b" * 40,
                    "files_changed": 3,
                    "detected_at": "2026-06-29 11:00 UTC",
                    "notified_immediately": True,
                }
            ],
        )
        assert "Deploy fix" in body
        assert "[sent immediately]" in body


class TestRendererEnvironmentLabel:
    def test_subject_uses_display_label(self):
        subject, _html = render_deploy_email(
            repo_alias="p",
            server_id="s",
            environment="production",
            environment_label="Production EU",
            commit_hash="a" * 40,
            commit_message="Regular deploy",
            commit_author="dev",
            files_changed=1,
            commit_count=1,
            contributors=["dev@example.com"],
            branch="main",
            detected_at="2026-01-01 00:00:00 UTC",
            previous_commit_hash=None,
            branding=BrandingConfig(),
        )
        assert "[Production EU]" in subject


class TestRuleMatching:
    def test_find_first_matching_rule(self):
        rules = [
            ServerNotificationRule(
                server_id="web-01",
                environments=["production"],
                recipients=["b@x.com"],
                subject_template="custom",
            ),
            ServerNotificationRule(server_id="*", environments=["production"], recipients=["a@x.com"]),
        ]
        assert _find_matching_rule(rules, "web-01", "production").subject_template == "custom"

    def test_resolve_recipients_merges_rules(self):
        rules = [
            ServerNotificationRule(server_id="*", environments=["production"], recipients=["a@x.com"]),
            ServerNotificationRule(server_id="web-01", environments=["production"], recipients=["b@x.com"]),
        ]
        assert _resolve_recipients(rules, "web-01", "production") == ["a@x.com", "b@x.com"]


class TestDeliveryLog:
    @pytest.fixture
    def db_session(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine)
        session = Session()
        try:
            with patch("api.notifications.delivery_log.get_session") as mock_get:
                def _gen():
                    yield session
                mock_get.return_value = _gen()
                yield session
        finally:
            session.close()

    def test_record_delivery_persists_row(self, db_session):
        record_delivery(
            notification_type="immediate",
            server_id="web-01",
            environment="production",
            repo_alias="api",
            subject="Test subject",
            recipient_count=2,
            status="sent",
            provider="smtp",
        )
        row = db_session.query(NotificationDelivery).one()
        assert row.status == "sent"
        assert row.recipient_count == 2
        assert row.repo_alias == "api"
