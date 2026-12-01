"""Public rollout and persisted policy contracts."""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from uuid import UUID

import yaml  # type: ignore[import-untyped]
from pydantic import Field, PositiveInt, model_validator

from services.registry.schemas import Digest, Name, StrictModel

RolloutStatus = Literal[
    "pending",
    "running",
    "paused",
    "succeeded",
    "rolling_back",
    "rolled_back",
    "aborted",
]
Percent = Annotated[int, Field(ge=1, le=100)]
Seconds = Annotated[float, Field(ge=1, le=86400, allow_inf_nan=False)]
Fraction = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
ErrorLimit = Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)]
Samples = Annotated[int, Field(ge=2, le=60)]
InFlightLimit = Annotated[int, Field(ge=1, le=20)]


class Selector(StrictModel):
    platform: Name | None = None
    site: Name | None = None
    cohort: Name | None = None


class PolicyOverrides(StrictModel):
    stages: Annotated[list[Percent], Field(min_length=1, max_length=10)] | None = None
    stage_bake_seconds: (
        Annotated[list[Seconds], Field(min_length=1, max_length=10)] | None
    ) = None
    soak_seconds: Seconds | None = None
    stage_timeout_seconds: Seconds | None = None
    heartbeat_max_age_seconds: Seconds | None = None
    min_samples_per_robot: Samples | None = None
    max_in_flight: InFlightLimit | None = None
    max_latency_increase: Fraction | None = None
    max_error_rate_increase: ErrorLimit | None = None
    max_detection_rate_drop: Fraction | None = None
    max_missing_heartbeat_fraction: Fraction | None = None
    max_smoke_failures: Annotated[int, Field(ge=0, le=20)] | None = None


class RolloutPolicy(StrictModel):
    stages: Annotated[list[Percent], Field(min_length=1, max_length=10)]
    stage_bake_seconds: (
        Annotated[list[Seconds], Field(min_length=1, max_length=10)] | None
    ) = None
    soak_seconds: Seconds
    stage_timeout_seconds: Seconds
    heartbeat_max_age_seconds: Seconds
    min_samples_per_robot: Samples
    max_in_flight: InFlightLimit = 2
    max_latency_increase: Fraction
    max_error_rate_increase: ErrorLimit
    max_detection_rate_drop: Fraction
    max_missing_heartbeat_fraction: Fraction
    max_smoke_failures: Annotated[int, Field(ge=0, le=20)]

    @model_validator(mode="after")
    def validate_schedule(self) -> Self:
        if sorted(set(self.stages)) != self.stages or self.stages[-1] != 100:
            raise ValueError("Stages must strictly increase and end at 100 percent")
        if self.stage_bake_seconds and len(self.stage_bake_seconds) != len(self.stages):
            raise ValueError("Provide one bake time per configured stage")
        bake_seconds = self.stage_bake_seconds or [self.soak_seconds]
        if self.stage_timeout_seconds <= max(
            max(bake_seconds), self.heartbeat_max_age_seconds
        ):
            raise ValueError(
                "Stage timeout must exceed bake time and heartbeat max age"
            )
        return self


def read_policy(path: Path) -> RolloutPolicy:
    return RolloutPolicy.model_validate(yaml.safe_load(path.read_bytes()))


class RolloutCreate(StrictModel):
    target_digest: Digest
    baseline_digest: Digest
    selector: Selector
    policy: PolicyOverrides | None = None

    @model_validator(mode="after")
    def new_digest(self) -> Self:
        if self.target_digest == self.baseline_digest:
            raise ValueError("Target and baseline must be different approved artifacts")
        return self


class RolloutAction(StrictModel):
    reason: Annotated[str, Field(min_length=1, max_length=500)]


class CohortHealth(StrictModel):
    robots: int
    samples: int
    p95_latency_ms: float | None = None
    error_rate: float | None = None
    detection_rate: float | None = None
    smoke_failures: int = 0
    missing_heartbeats: int = 0


class Health(StrictModel):
    updated: CohortHealth
    control: CohortHealth
    control_source: Literal["live", "pre_rollout"]
    violations: list[str]
    waiting: list[str]


class StageOut(StrictModel):
    percent: Percent
    target_count: PositiveInt
    bake_seconds: Seconds
    bake_started_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    result: str | None


class MemberOut(StrictModel):
    robot_id: UUID
    site: str
    platform: str
    assigned_stage: int | None
    assigned_digest: Digest | None
    observed_digest: Digest | None
    heartbeat_sequence: int
    last_seen: datetime | None
    status: str | None


class VersionCount(StrictModel):
    digest: Digest | None
    robots: int


class RolloutOut(StrictModel):
    id: UUID
    target_digest: Digest
    baseline_digest: Digest
    selector: Selector
    policy: RolloutPolicy
    status: RolloutStatus
    stage_percent: Percent | None
    created_at: datetime
    updated_at: datetime
    reason: str | None
    stages: list[StageOut]
    robots: list[MemberOut]
    versions: list[VersionCount]
    health: Health | None
    breach_at: datetime | None
    rollback_completed_at: datetime | None


class RolloutList(StrictModel):
    items: list[RolloutOut]


class AuditOut(StrictModel):
    id: int
    rollout_id: UUID
    event: str
    stage_percent: Percent | None
    robot_id: UUID | None
    details: dict[str, Any]
    occurred_at: datetime


class AuditList(StrictModel):
    items: list[AuditOut]
    next_after: int | None
