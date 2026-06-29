"""SQLAlchemy ORM models for CXL Sentinel."""

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, Integer, String, Text, UniqueConstraint, Index, CheckConstraint,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _utcnow():
    return datetime.now(timezone.utc)


class DeployEvent(Base):
    __tablename__ = "deploy_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    server_id = Column(String(128), nullable=False)
    environment = Column(String(32), nullable=False)
    repo_alias = Column(String(128), nullable=False)
    branch = Column(String(128), nullable=False, default="main")
    commit_hash = Column(String(64), nullable=False)
    commit_message = Column(Text, nullable=True)
    commit_author = Column(String(256), nullable=True)
    commit_timestamp = Column(DateTime(timezone=True), nullable=True)
    previous_commit_hash = Column(String(64), nullable=True)
    files_changed = Column(Integer, default=0)
    commit_count = Column(Integer, default=1)
    contributors = Column(Text, nullable=True)  # JSON array of unique author emails
    detected_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    notified_immediately = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        UniqueConstraint("server_id", "repo_alias", "commit_hash", name="uq_server_repo_commit"),
        CheckConstraint("environment IN ('production', 'staging')", name="ck_environment"),
        Index("idx_events_server", "server_id"),
        Index("idx_events_repo", "repo_alias"),
        Index("idx_events_env", "environment"),
        Index("idx_events_detected", "detected_at"),
    )


class ServerHeartbeat(Base):
    __tablename__ = "server_heartbeats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    server_id = Column(String(128), nullable=False, unique=True)
    environment = Column(String(32), nullable=False)
    repos_watched = Column(Text, nullable=True)  # JSON array
    agent_version = Column(String(32), nullable=True)
    last_seen = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class DigestState(Base):
    __tablename__ = "digest_state"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_key = Column(String(256), nullable=False, unique=True)
    last_sent_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    notification_type = Column(String(32), nullable=False)  # immediate | digest
    server_id = Column(String(128), nullable=False)
    environment = Column(String(32), nullable=False)
    repo_alias = Column(String(128), nullable=True)
    subject = Column(String(512), nullable=False)
    recipient_count = Column(Integer, nullable=False, default=0)
    status = Column(String(16), nullable=False)  # sent | failed
    provider = Column(String(16), nullable=False)  # smtp | sendgrid | none
    provider_message_id = Column(String(256), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "notification_type IN ('immediate', 'digest')",
            name="ck_notification_type",
        ),
        CheckConstraint("status IN ('sent', 'failed')", name="ck_delivery_status"),
        Index("idx_delivery_created", "created_at"),
        Index("idx_delivery_server", "server_id"),
    )


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=False, unique=True)
    token_hash = Column(String(128), nullable=False, unique=True)
    role = Column(String(32), nullable=False, default="agent")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        CheckConstraint("role IN ('agent', 'admin', 'readonly')", name="ck_role"),
    )
