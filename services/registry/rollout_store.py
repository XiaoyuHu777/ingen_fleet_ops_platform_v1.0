"""Shared database transaction lock and exact accepted-heartbeat audit."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from services.registry.models import Rollout, RolloutAudit, RolloutMember, RolloutStage

ACTIVE_ROLLOUTS = ("pending", "running", "paused", "rolling_back")
WRITE_LOCK = 471922006010
LEADER_LOCK = 471922006011


def lock_changes(db: Session, *, wait: bool = True) -> bool:
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        if not wait:
            return bool(db.scalar(select(func.pg_try_advisory_xact_lock(WRITE_LOCK))))
        db.execute(select(func.pg_advisory_xact_lock(WRITE_LOCK)))
    elif dialect == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    return True


def active_member(db: Session, robot_id: UUID) -> RolloutMember | None:
    return db.scalar(
        select(RolloutMember)
        .join(Rollout, Rollout.id == RolloutMember.rollout_id)
        .where(RolloutMember.robot_id == robot_id, Rollout.status.in_(ACTIVE_ROLLOUTS))
    )


def health_fields(summary: dict[str, Any]) -> dict[str, Any]:
    fields = {}
    status = summary.get("status")
    if status in ("healthy", "starting", "degraded", "unhealthy"):
        fields["status"] = status
    reason = summary.get("status_reason")
    if reason in ("simulated_digest", "smoke_test"):
        fields["status_reason"] = reason
    safe = summary.get("safe_to_update")
    if type(safe) is bool:
        fields["safe_to_update"] = safe
    for field in ("error_count", "smoke_test_failure_count"):
        value = summary.get(field)
        if type(value) is int and 0 <= value < 2**63:
            fields[field] = value
    for field, minimum, maximum in (
        ("inference_latency_ms", 0.000001, 1e7),
        ("synthetic_detection_rate", 0, 1),
    ):
        value = summary.get(field)
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and minimum <= value <= maximum
        ):
            fields[field] = value
    return fields


def add_observation(
    db: Session,
    robot_id: UUID,
    sequence: int,
    at: datetime,
    current_digest: str | None,
    previous_digest: str | None,
    summary: dict[str, Any],
) -> None:
    member = active_member(db, robot_id)
    if member is None:
        return
    rollout = db.get(Rollout, member.rollout_id)
    assert rollout is not None
    stage = db.get(RolloutStage, (rollout.id, rollout.stage_index))
    db.add(
        RolloutAudit(
            rollout_id=rollout.id,
            robot_id=robot_id,
            sequence=sequence,
            event="robot_observed",
            stage_percent=stage.percent if stage else None,
            details={
                "digest": current_digest,
                "previous_digest": previous_digest,
                "heartbeat_sequence": sequence,
                "health_summary": health_fields(summary),
            },
            occurred_at=at,
        )
    )
