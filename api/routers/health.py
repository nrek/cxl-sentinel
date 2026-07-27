"""Health check endpoints.

Unauthenticated ``GET /health`` stays shallow (liveness).
Authenticated ``GET /health/checks`` (admin/readonly) reports DB + notification readiness.
"""

from pathlib import Path

from fastapi import APIRouter, Depends, Request

from api.auth import require_role
from api.config_validate import health_checks_payload
from api.schemas import HealthChecksResponse, HealthResponse

router = APIRouter()

_VERSION_FILE = Path(__file__).resolve().parent.parent.parent / "VERSION"


def _get_version() -> str:
    try:
        return _VERSION_FILE.read_text().strip()
    except OSError:
        return "unknown"


@router.get("/health", response_model=HealthResponse)
async def health_check():
    return HealthResponse(status="healthy", version=_get_version())


@router.get(
    "/health/checks",
    response_model=HealthChecksResponse,
    dependencies=[Depends(require_role("admin", "readonly"))],
)
async def health_checks(request: Request):
    config = getattr(request.app.state, "config", None)
    payload = health_checks_payload(config, version=_get_version())
    return HealthChecksResponse(**payload)
