"""Heartbeat endpoint for agent liveness tracking."""

import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from api.auth import require_role
from api.database import get_session
from api.diagnostics import DiagnosticOperation, DiagnosticReason, log_diagnostic
from api.models import ServerHeartbeat
from api.schemas import HeartbeatCreate, HeartbeatResponse

logger = logging.getLogger("sentinel.api.heartbeat")

router = APIRouter()


@router.post(
    "/heartbeat",
    response_model=HeartbeatResponse,
    dependencies=[Depends(require_role("agent", "admin"))],
)
async def receive_heartbeat(
    payload: HeartbeatCreate,
    session: Session = Depends(get_session),
):
    now = datetime.now(timezone.utc)
    repos_json = json.dumps(payload.repos_watched)

    existing = session.query(ServerHeartbeat).filter(
        ServerHeartbeat.server_id == payload.server_id,
    ).first()

    if existing:
        existing.environment = payload.environment
        existing.repos_watched = repos_json
        existing.agent_version = payload.agent_version
        existing.last_seen = now
    else:
        hb = ServerHeartbeat(
            server_id=payload.server_id,
            environment=payload.environment,
            repos_watched=repos_json,
            agent_version=payload.agent_version,
            last_seen=now,
        )
        session.add(hb)

    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        logger.exception("Heartbeat DB commit failed for server_id=%s", payload.server_id)
        raise

    logger.debug("Heartbeat from %s (v%s)", payload.server_id, payload.agent_version)
    log_diagnostic(
        DiagnosticOperation.HEARTBEAT,
        "success",
        DiagnosticReason.HEARTBEAT_OK,
        server_id=payload.server_id,
        environment=payload.environment,
        agent_version=payload.agent_version,
    )
    return HeartbeatResponse(status="ok", server_time=now)
