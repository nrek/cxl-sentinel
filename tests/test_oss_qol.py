"""Tests for Wave A OSS QoL: redaction, install snippets, config doctor."""

import textwrap
from pathlib import Path

from api.config import (
    ApiConfig,
    NotificationsConfig,
    SendGridConfig,
    ServerNotificationRule,
    load_api_config,
)
from api.config_validate import health_checks_payload, run_doctor, validate_notifications
from api.install_snippets import build_install_snippets
from api.notifications.redact import redact_sensitive_json, redact_sensitive_mapping
from api.routers import health as health_router
from api.schemas import HealthChecksResponse, HealthResponse


class TestRedact:
    def test_mapping_redacts_sensitive_keys(self):
        out = redact_sensitive_mapping({
            "repo_alias": "app",
            "api_key": "sk-secret",
            "commit_message": "deploy",
            "SMTP_PASSWORD": "hunter2",
        })
        assert out["repo_alias"] == "app"
        assert out["commit_message"] == "deploy"
        assert out["api_key"] == "[redacted]"
        assert out["SMTP_PASSWORD"] == "[redacted]"

    def test_json_nested(self):
        out = redact_sensitive_json({
            "meta": {"authorization": "Bearer x", "branch": "main"},
            "items": [{"token": "t1", "ok": True}],
        })
        assert out["meta"]["authorization"] == "[redacted]"
        assert out["meta"]["branch"] == "main"
        assert out["items"][0]["token"] == "[redacted]"
        assert out["items"][0]["ok"] is True


class TestInstallSnippets:
    def test_agent_yaml_uses_oss_repos_schema(self):
        snippets = build_install_snippets(
            api_url="https://sentinel.example.com/api/v1",
            token="sk-test",
            repo_alias="front-end",
            environment="production",
            server_id="prod-web-01",
            repo_path="/var/www/front-end",
        )
        yaml_text = snippets["agent_yaml"]
        assert "repos:" in yaml_text
        assert "alias: \"front-end\"" in yaml_text
        assert "path: \"/var/www/front-end\"" in yaml_text
        assert "repos_watched" not in yaml_text
        assert "api_token: \"sk-test\"" in yaml_text
        assert "/events" in snippets["curl_example"]
        assert "Bearer sk-test" in snippets["curl_example"]


class TestDoctor:
    def test_fails_when_no_provider(self):
        n = NotificationsConfig(
            rules=[ServerNotificationRule(recipients=["a@example.com"])],
        )
        checks = validate_notifications(n)
        by_name = {c.name: c for c in checks}
        assert by_name["email_provider"].level == "error"

    def test_ok_with_sendgrid_and_rules(self, tmp_path: Path):
        cfg = textwrap.dedent(
            """
            sentinel:
              database_url: "sqlite:///:memory:"
            notifications:
              sendgrid:
                enabled: true
                api_key: "SG.xxx"
                from_address: "noreply@example.com"
              rules:
                - server_id: "*"
                  environments: [production]
                  recipients: [ops@example.com]
            """
        ).strip()
        path = tmp_path / "config.yaml"
        path.write_text(cfg, encoding="utf-8")
        config = load_api_config(str(path))
        report = run_doctor(config, check_db=False)
        assert report.ok
        levels = {c.name: c.level for c in report.checks}
        assert levels["email_provider"] == "ok"
        assert levels["notification_rules"] == "ok"

    def test_health_checks_payload(self, tmp_path: Path):
        db = tmp_path / "doctor.db"
        config = ApiConfig(
            database_url=f"sqlite:///{db.as_posix()}",
            notifications=NotificationsConfig(
                sendgrid=SendGridConfig(
                    enabled=True, api_key="SG.x", from_address="a@example.com"
                ),
                rules=[ServerNotificationRule(recipients=["ops@example.com"])],
            ),
        )
        payload = health_checks_payload(config, version="0.1.0")
        assert payload["version"] == "0.1.0"
        assert payload["ok"] is True
        assert payload["status"] == "healthy"
        assert any(c["name"] == "database" and c["ok"] for c in payload["checks"])


class TestHealthRoutes:
    def test_shallow_health_response_model(self):
        import asyncio

        result = asyncio.run(health_router.health_check())
        assert isinstance(result, HealthResponse)
        assert result.status == "healthy"
        assert result.version

    def test_health_checks_route_requires_admin_dependency(self):
        route = next(
            r for r in health_router.router.routes
            if getattr(r, "path", None) == "/health/checks"
        )
        assert route.response_model is HealthChecksResponse
        assert route.dependencies

