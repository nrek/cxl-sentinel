"""SQLite schema migrations applied at startup."""

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger("sentinel.api.sqlite_migrations")


def apply_sqlite_migrations(engine: Engine) -> None:
    """Run incremental SQLite schema patches at startup."""
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if "notification_deliveries" not in tables:
        with engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE notification_deliveries (
                    id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    notification_type VARCHAR(32) NOT NULL,
                    server_id VARCHAR(128) NOT NULL,
                    environment VARCHAR(32) NOT NULL,
                    repo_alias VARCHAR(128),
                    subject VARCHAR(512) NOT NULL,
                    recipient_count INTEGER NOT NULL DEFAULT 0,
                    status VARCHAR(16) NOT NULL,
                    provider VARCHAR(16) NOT NULL,
                    provider_message_id VARCHAR(256),
                    error_message TEXT,
                    created_at DATETIME NOT NULL,
                    CONSTRAINT ck_notification_type CHECK (
                        notification_type IN ('immediate', 'digest')
                    ),
                    CONSTRAINT ck_delivery_status CHECK (status IN ('sent', 'failed'))
                )
            """))
            conn.execute(text(
                "CREATE INDEX idx_delivery_created ON notification_deliveries (created_at)"
            ))
            conn.execute(text(
                "CREATE INDEX idx_delivery_server ON notification_deliveries (server_id)"
            ))
        logger.info("Created notification_deliveries table")

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM deploy_events LIMIT 0"))
            conn.execute(text("SELECT 1 FROM digest_state LIMIT 0"))
            logger.debug("SQLite schema looks current")
    except Exception:
        logger.warning(
            "Schema check failed — run `python api/manage.py init-db` to create or recreate tables."
        )
