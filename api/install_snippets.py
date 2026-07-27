"""Install snippet builders for OSS agent onboarding (no SaaS tenancy)."""

import json
from datetime import datetime, timezone


def suggested_server_id(environment: str, name_hint: str | None = None) -> str:
    base = (environment or "server").replace("-", "_")
    if name_hint:
        cleaned = "".join(ch if ch.isalnum() else "-" for ch in name_hint.lower()).strip("-")
        if cleaned and cleaned != base:
            return f"{cleaned}-01"
    return f"{base}-01"


def build_agent_yaml_snippet(
    api_url: str,
    token: str,
    repo_alias: str,
    environment: str,
    server_id: str,
    *,
    repo_path: str = "/var/www/my-app",
    branch: str = "main",
) -> str:
    """Emit OSS agent.yaml shape matching agent/agent.yaml.example."""
    return (
        f"sentinel:\n"
        f"  api_url: \"{api_url}\"\n"
        f"  api_token: \"{token}\"\n"
        f"  server_id: \"{server_id}\"\n"
        f"  environment: \"{environment}\"\n"
        f"  scan_interval: \"5m\"\n"
        f"  state_file: \"/var/lib/sentinel/state.json\"\n"
        f"\n"
        f"repos:\n"
        f"  - alias: \"{repo_alias}\"\n"
        f"    path: \"{repo_path}\"\n"
        f"    branch: \"{branch}\"\n"
        f"\n"
        f"logging:\n"
        f"  level: \"INFO\"\n"
        f"  file: \"/var/log/sentinel/agent.log\"\n"
        f"  max_bytes: 10485760\n"
        f"  backup_count: 5\n"
    )


def build_curl_deploy_example(
    api_url: str,
    token: str,
    repo_alias: str,
    environment: str,
    server_id: str,
) -> str:
    detected_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "server_id": server_id,
        "environment": environment,
        "repo_alias": repo_alias,
        "commit_hash": "abc123def456",
        "commit_message": "Deploy from CI",
        "commit_count": 1,
        "files_changed": 1,
        "contributors": [],
        "branch": "main",
        "detected_at": detected_at,
    }
    body = json.dumps(payload, indent=2)
    base = api_url.rstrip("/")
    return (
        f"curl -sS -X POST \"{base}/events\" \\\n"
        f"  -H \"Authorization: Bearer {token}\" \\\n"
        f"  -H \"Content-Type: application/json\" \\\n"
        f"  -d '{body}'"
    )


def build_install_snippets(
    api_url: str,
    token: str,
    repo_alias: str,
    environment: str,
    server_id: str | None = None,
    *,
    repo_path: str = "/var/www/my-app",
    branch: str = "main",
) -> dict[str, str]:
    sid = server_id or suggested_server_id(environment)
    return {
        "api_url": api_url,
        "repo_alias": repo_alias,
        "environment": environment,
        "suggested_server_id": sid,
        "agent_yaml": build_agent_yaml_snippet(
            api_url, token, repo_alias, environment, sid,
            repo_path=repo_path, branch=branch,
        ),
        "curl_example": build_curl_deploy_example(
            api_url, token, repo_alias, environment, sid
        ),
    }
