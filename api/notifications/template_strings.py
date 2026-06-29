"""Simple {{variable}} substitution for optional rule-level templates."""


def render_template_string(template: str, variables: dict[str, str]) -> str:
    result = template
    for key, value in variables.items():
        result = result.replace(f"{{{{{key}}}}}", value)
    return result


def wrap_body_template_html(body: str) -> str:
    """Wrap a plain-text body template in minimal HTML for email clients."""
    escaped = (
        body.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    html_body = escaped.replace("\n", "<br>\n")
    return (
        '<!DOCTYPE html><html><body style="font-family:sans-serif;font-size:15px;'
        'line-height:1.6;color:#1a1a2e;">'
        f'<div>{html_body}</div></body></html>'
    )
