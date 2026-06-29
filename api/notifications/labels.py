"""Human-readable environment labels for notification copy."""


def resolve_environment_display_label(
    environment: str,
    labels: dict[str, str] | None = None,
) -> str:
    """Return configured display label or a title-cased fallback."""
    if labels and environment in labels:
        return labels[environment]
    return environment.replace("_", " ").title()
