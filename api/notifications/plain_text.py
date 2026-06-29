"""Plain-text email bodies for deploy and digest notifications."""


def render_deploy_plain_text(
    *,
    repo_alias: str,
    server_id: str,
    environment_label: str,
    commit_hash: str,
    commit_message: str,
    commit_author: str,
    files_changed: int,
    commit_count: int,
    contributors: list[str],
    branch: str,
    detected_at: str,
) -> str:
    contributor_count = len(contributors) if contributors else 1
    contributors_display = ", ".join(contributors) if contributors else commit_author
    commit_label = "commit" if commit_count == 1 else "commits"
    contributor_label = "contributor" if contributor_count == 1 else "contributors"

    lines = [
        f"{repo_alias} updated on {environment_label}",
        "",
        f"Server: {server_id}",
        f"Branch: {branch}",
        f"Detected: {detected_at}",
        "",
        f"Commits: {commit_count} {commit_label}",
        f"Files changed: {files_changed}",
        f"{contributor_label.title()}: {contributor_count} ({contributors_display})",
        "",
        f"Latest commit ({commit_hash[:12]}):",
        commit_message or "(no message)",
        f"Author: {commit_author or 'unknown'}",
    ]
    return "\n".join(lines)


def render_digest_plain_text(
    *,
    server_alias: str,
    server_id: str,
    environment_label: str,
    events: list[dict],
) -> str:
    total_events = len(events)
    total_files = sum(ev.get("files_changed", 0) for ev in events)
    total_commits = sum(ev.get("commit_count", 1) for ev in events)

    lines = [
        f"Deploy digest — {server_alias} ({environment_label})",
        "",
        f"Server ID: {server_id}",
        f"Deploys: {total_events}",
        f"Total commits: {total_commits}",
        f"Total files changed: {total_files}",
        "",
        "Events:",
    ]

    for ev in events:
        msg = (ev.get("commit_message") or "(no message)").split("\n", 1)[0][:120]
        repo = ev.get("repo_alias", "")
        author = ev.get("commit_author", "unknown")
        short_hash = (ev.get("commit_hash") or "")[:12]
        files = ev.get("files_changed", 0)
        det = ev.get("detected_at", "")
        immediate = " [sent immediately]" if ev.get("notified_immediately") else ""
        lines.append(
            f"- {msg}{immediate}\n  {repo} · {author} · {short_hash} · {files} files · {det}"
        )

    return "\n".join(lines)
