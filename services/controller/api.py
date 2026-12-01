"""Operator-only rollout commands and readback."""

import hashlib
import math
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.controller.engine import Reconciler, approved_artifacts, members, stages
from services.controller.health import at_utc
from services.controller.schemas import (
    AuditList,
    AuditOut,
    Health,
    MemberOut,
    RolloutAction,
    RolloutCreate,
    RolloutList,
    RolloutOut,
    RolloutPolicy,
    StageOut,
    VersionCount,
)
from services.registry.api_v1 import DB, fail, operator
from services.registry.models import (
    DesiredState,
    Enrollment,
    ReportedState,
    Robot,
    Rollout,
    RolloutAudit,
    RolloutMember,
    RolloutStage,
)
from services.registry.rollout_store import ACTIVE_ROLLOUTS, health_fields, lock_changes
from services.registry.schemas import ErrorEnvelope

router = APIRouter(
    prefix="/v1/rollouts",
    dependencies=[Depends(operator)],
    tags=["rollouts"],
    responses={
        401: {
            "model": ErrorEnvelope,
            "description": "Valid operator credential required",
        },
        404: {"model": ErrorEnvelope, "description": "Rollout not found"},
        409: {"model": ErrorEnvelope, "description": "Request conflict"},
        422: {"model": ErrorEnvelope, "description": "Invalid rollout request"},
    },
)
RequestKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=128)
]


def maybe_utc(value: datetime | None) -> datetime | None:
    return at_utc(value) if value is not None else None


def get_rollout(db: Session, rollout_id: UUID) -> Rollout:
    row = db.get(Rollout, rollout_id)
    if row is None:
        fail(404, "rollout_not_found", "Rollout not found")
    return row


def get_versions(db: Session) -> list[VersionCount]:
    query = (
        select(ReportedState.current_digest, func.count(ReportedState.robot_id))
        .group_by(ReportedState.current_digest)
        .order_by(ReportedState.current_digest)
    )
    return [
        VersionCount(digest=digest, robots=count) for digest, count in db.execute(query)
    ]


def as_response(
    db: Session, row: Rollout, versions: list[VersionCount] | None = None
) -> RolloutOut:
    stage_rows = stages(db, row.id)
    member_rows = members(db, row.id)
    return RolloutOut.model_validate(
        {
            "id": row.id,
            "target_digest": f"sha256:{row.target_digest}",
            "baseline_digest": f"sha256:{row.baseline_digest}",
            "selector": row.selector,
            "policy": row.policy,
            "status": row.status,
            "stage_percent": (
                stage_rows[row.stage_index].percent if row.stage_index >= 0 else None
            ),
            "created_at": at_utc(row.created_at),
            "updated_at": at_utc(row.updated_at),
            "reason": row.reason,
            "stages": [
                StageOut(
                    percent=stage.percent,
                    target_count=stage.target_count,
                    bake_seconds=stage.bake_seconds,
                    bake_started_at=maybe_utc(stage.bake_started_at),
                    started_at=maybe_utc(stage.started_at),
                    completed_at=maybe_utc(stage.completed_at),
                    result=stage.result,
                )
                for stage in stage_rows
            ],
            "robots": [
                MemberOut(
                    robot_id=state.member.robot_id,
                    site=state.member.site,
                    platform=state.member.platform,
                    assigned_stage=state.member.assigned_stage,
                    assigned_digest=state.member.assigned_digest,
                    observed_digest=state.reported.current_digest,
                    heartbeat_sequence=state.reported.heartbeat_sequence,
                    last_seen=maybe_utc(state.reported.last_seen),
                    status=health_fields(state.reported.health_summary).get("status"),
                )
                for state in member_rows
            ],
            "versions": versions if versions is not None else get_versions(db),
            "health": Health.model_validate(row.health) if row.health else None,
            "breach_at": maybe_utc(row.breach_at),
            "rollback_completed_at": maybe_utc(row.rollback_completed_at),
        }
    )


@router.post(
    "",
    status_code=201,
    responses={200: {"model": RolloutOut, "description": "Identical create replay"}},
)
def create(
    payload: RolloutCreate,
    db: DB,
    request: Request,
    response: Response,
    idempotency_key: RequestKey = None,
) -> RolloutOut:
    lock_changes(db)
    request_hash = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
    if idempotency_key:
        existing = db.scalar(
            select(Rollout).where(Rollout.idempotency_key == idempotency_key)
        )
        if existing is not None:
            if existing.request_hash != request_hash:
                fail(409, "rollout_replay_conflict", "Key was used for another rollout")
            response.status_code = 200
            return as_response(db, existing)

    default = RolloutPolicy.model_validate(request.app.state.policy)
    overrides = payload.policy.model_dump(exclude_none=True) if payload.policy else {}
    try:
        policy = RolloutPolicy.model_validate(default.model_dump() | overrides)
    except ValidationError:
        fail(
            422,
            "invalid_rollout_policy",
            "The requested rollout policy is inconsistent",
        )
    selector = payload.selector
    query = (
        select(Robot)
        .where(
            select(Enrollment.token_hash)
            .where(Enrollment.robot_id == Robot.id, Enrollment.revoked_at.is_(None))
            .exists()
        )
        .order_by(Robot.created_at, Robot.id)
    )
    if selector.platform:
        query = query.where(Robot.platform == selector.platform)
    if selector.site:
        query = query.where(Robot.site == selector.site)
    robots = [
        row
        for row in db.scalars(query)
        if not selector.cohort or selector.cohort in row.cohort_labels
    ]
    if not robots:
        fail(409, "empty_rollout_scope", "The selector matched no enrolled robots")
    conflict = db.scalar(
        select(RolloutMember.robot_id)
        .join(Rollout, Rollout.id == RolloutMember.rollout_id)
        .where(
            RolloutMember.robot_id.in_([row.id for row in robots]),
            Rollout.status.in_(ACTIVE_ROLLOUTS),
        )
        .limit(1)
    )
    if conflict:
        fail(409, "rollout_overlap", "The selector overlaps an active rollout")
    incompatible_desired = db.scalar(
        select(DesiredState.robot_id)
        .where(
            DesiredState.robot_id.in_([robot.id for robot in robots]),
            DesiredState.target_digest.is_not(None),
            DesiredState.target_digest != payload.baseline_digest,
        )
        .limit(1)
    )
    if incompatible_desired:
        fail(
            409,
            "rollout_desired_conflict",
            "A selected robot has a different desired digest",
        )
    now = datetime.now(UTC)
    row = Rollout(
        target_digest=payload.target_digest.removeprefix("sha256:"),
        baseline_digest=payload.baseline_digest.removeprefix("sha256:"),
        selector=selector.model_dump(mode="json"),
        policy=policy.model_dump(mode="json"),
        status="pending",
        stage_index=-1,
        idempotency_key=idempotency_key,
        request_hash=request_hash if idempotency_key else None,
        created_at=now,
        updated_at=now,
        deadline_at=now + timedelta(seconds=policy.stage_timeout_seconds),
    )
    if approved_artifacts(db, row) != {row.target_digest, row.baseline_digest}:
        fail(409, "rollout_artifact_not_approved", "Both artifacts must be approved")
    db.add(row)
    db.flush()
    bake_times = policy.stage_bake_seconds or [policy.soak_seconds] * len(policy.stages)
    db.add_all(
        RolloutStage(
            rollout_id=row.id,
            index=index,
            percent=percent,
            target_count=math.ceil(len(robots) * percent / 100),
            bake_seconds=bake,
        )
        for index, (percent, bake) in enumerate(
            zip(policy.stages, bake_times, strict=True)
        )
    )
    db.add_all(
        RolloutMember(
            rollout_id=row.id,
            robot_id=robot.id,
            position=index,
            site=robot.site,
            platform=robot.platform,
        )
        for index, robot in enumerate(robots)
    )
    db.flush()
    execution = Reconciler(db, row, now)
    execution.event(
        "rollout_created",
        {
            "selector": row.selector,
            "baseline_digest": payload.baseline_digest,
            "target_digest": payload.target_digest,
            "selected_robots": len(robots),
            "policy": row.policy,
            "reason": "Operator created rollout",
        },
    )
    for state in execution.members:
        sample = execution.latest.get(state.member.robot_id)
        execution.event(
            "robot_snapshot",
            {
                "digest": state.reported.current_digest,
                "previous_digest": state.reported.previous_digest,
                "heartbeat_sequence": state.reported.heartbeat_sequence,
                "last_seen": sample.at.isoformat() if sample else None,
                "health_summary": sample.summary if sample else {},
                "reason": "Last accepted heartbeat at rollout creation",
            },
            state.member.robot_id,
        )
    db.commit()
    return as_response(db, row)


@router.get("")
def list_rollouts(
    db: DB, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> RolloutList:
    latest = (
        select(Rollout)
        .order_by(Rollout.status.in_(ACTIVE_ROLLOUTS).desc(), Rollout.created_at.desc())
        .limit(limit)
    )
    versions = get_versions(db)
    return RolloutList(
        items=[as_response(db, row, versions) for row in db.scalars(latest)]
    )


@router.get("/{rollout_id}")
def detail(rollout_id: UUID, db: DB) -> RolloutOut:
    return as_response(db, get_rollout(db, rollout_id))


@router.get("/{rollout_id}/audit")
def audit(
    rollout_id: UUID,
    db: DB,
    after: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
    include_observations: bool = True,
    recent: bool = False,
) -> AuditList:
    get_rollout(db, rollout_id)
    query = select(RolloutAudit).where(RolloutAudit.rollout_id == rollout_id)
    if after is not None:
        query = query.where(
            RolloutAudit.id < after if recent else RolloutAudit.id > after
        )
    if not include_observations:
        query = query.where(
            RolloutAudit.event.not_in(("robot_observed", "robot_snapshot"))
        )
    events = list(
        db.scalars(
            query.order_by(RolloutAudit.id.desc() if recent else RolloutAudit.id).limit(
                limit + 1
            )
        )
    )
    return AuditList(
        items=[
            AuditOut(
                id=event.id,
                rollout_id=event.rollout_id,
                event=event.event,
                stage_percent=event.stage_percent,
                robot_id=event.robot_id,
                details=event.details,
                occurred_at=at_utc(event.occurred_at),
            )
            for event in events[:limit]
        ],
        next_after=events[limit - 1].id if len(events) > limit else None,
    )


def apply_action(
    rollout_id: UUID,
    payload: RolloutAction,
    db: Session,
    action: Literal["pause", "resume", "abort"],
) -> RolloutOut:
    lock_changes(db)
    row = get_rollout(db, rollout_id)
    execution = Reconciler(db, row, datetime.now(UTC))
    if action == "pause" and row.status in ("pending", "running"):
        execution.pause(payload.reason)
    elif action == "resume" and row.status == "paused":
        if approved_artifacts(db, row) != {row.target_digest, row.baseline_digest}:
            fail(
                409, "rollout_artifact_not_approved", "Both artifacts must be approved"
            )
        execution.resume(payload.reason)
    elif action == "abort" and row.status in ("pending", "running", "paused"):
        execution.rollback(payload.reason, execution.now, outcome="aborted")
    else:
        fail(409, "invalid_rollout_action", "The rollout cannot take this action now")
    db.commit()
    return as_response(db, row)


@router.post("/{rollout_id}/pause")
def pause(rollout_id: UUID, payload: RolloutAction, db: DB) -> RolloutOut:
    return apply_action(rollout_id, payload, db, "pause")


@router.post("/{rollout_id}/resume")
def resume(rollout_id: UUID, payload: RolloutAction, db: DB) -> RolloutOut:
    return apply_action(rollout_id, payload, db, "resume")


@router.post("/{rollout_id}/abort")
def abort(rollout_id: UUID, payload: RolloutAction, db: DB) -> RolloutOut:
    return apply_action(rollout_id, payload, db, "abort")
