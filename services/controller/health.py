"""Stage health measurement from accepted fleet heartbeat samples."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from services.controller.schemas import CohortHealth, Health, RolloutPolicy
from services.registry.models import ReportedState, RolloutAudit
from services.registry.rollout_store import health_fields


def at_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def counter(summary: dict[str, Any], name: str) -> int | None:
    value = summary.get(name)
    return value if type(value) is int and 0 <= value < 2**63 else None


def real(
    summary: dict[str, Any], name: str, lower: float, upper: float
) -> float | None:
    value = summary.get(name)
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and lower <= value <= upper
    ):
        return float(value)
    return None


@dataclass(frozen=True)
class Sample:
    robot_id: UUID
    digest: str | None
    sequence: int
    at: datetime
    summary: dict[str, Any]

    @classmethod
    def from_audit(cls, row: RolloutAudit) -> "Sample":
        assert row.robot_id is not None and row.sequence is not None
        return cls(
            row.robot_id,
            row.details["digest"],
            row.sequence,
            at_utc(row.occurred_at),
            row.details["health_summary"],
        )

    @classmethod
    def from_report(cls, row: ReportedState) -> "Sample | None":
        if row.last_seen is None:
            return None
        return cls(
            row.robot_id,
            row.current_digest,
            row.heartbeat_sequence,
            at_utc(row.last_seen),
            health_fields(row.health_summary),
        )

    @property
    def metrics(self) -> tuple[float, float, int] | None:
        latency = real(self.summary, "inference_latency_ms", 0.000001, 1e7)
        detection = real(self.summary, "synthetic_detection_rate", 0, 1)
        errors = counter(self.summary, "error_count")
        if latency is None or detection is None or errors is None:
            return None
        return latency, detection, errors

    @property
    def smoke(self) -> int | None:
        return counter(self.summary, "smoke_test_failure_count")


@dataclass(frozen=True)
class Measurement:
    cohort: CohortHealth
    waiting: list[str]
    last_sample_at: datetime | None


def measure(
    robot_ids: Iterable[UUID],
    samples: dict[UUID, list[Sample]],
    latest: dict[UUID, Sample],
    digest: str,
    policy: RolloutPolicy,
    now: datetime,
) -> Measurement:
    members = tuple(robot_ids)
    waiting = []
    latencies: list[float] = []
    detections: list[float] = []
    errors, periods, smokes, missing = 0, 0, 0, 0
    newest = None
    for robot_id in members:
        last = latest.get(robot_id)
        if (
            last is None
            or (now - last.at).total_seconds() > policy.heartbeat_max_age_seconds
        ):
            missing += 1
            waiting.append(f"{robot_id}:heartbeat_missing")
            continue
        if last.digest != digest or last.summary.get("status") != "healthy":
            waiting.append(f"{robot_id}:awaiting_healthy_digest")
            continue
        if last.metrics is None:
            waiting.append(f"{robot_id}:missing_health_metrics")
            continue
        eligible = []
        for sample in samples.get(robot_id, []):
            metrics = sample.metrics
            if (
                sample.digest == digest
                and sample.summary.get("status") == "healthy"
                and metrics is not None
            ):
                eligible.append((sample, metrics))
        if (
            len(eligible) < policy.min_samples_per_robot
            or eligible[-1][0].sequence < last.sequence
        ):
            waiting.append(f"{robot_id}:too_few_samples")
        for sample, (latency, detection, _errors) in eligible:
            latencies.append(latency)
            detections.append(detection)
            newest = sample.at if newest is None else max(newest, sample.at)
        robot_periods = 0
        for (prior, (_, _, before)), (sample, (_, _, after)) in zip(
            eligible, eligible[1:], strict=False
        ):
            # A falling process-local counter is a reset; it provides no valid delta.
            if after >= before:
                errors += after - before
                robot_periods += sample.sequence - prior.sequence
            if sample.smoke is not None and prior.smoke is not None:
                smokes += max(0, sample.smoke - prior.smoke)
        if len(eligible) >= policy.min_samples_per_robot and not robot_periods:
            waiting.append(f"{robot_id}:awaiting_counter_delta")
        periods += robot_periods
    return Measurement(
        CohortHealth(
            robots=len(members),
            samples=len(latencies),
            p95_latency_ms=(
                sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1]
                if latencies
                else None
            ),
            error_rate=errors / periods if periods else None,
            detection_rate=sum(detections) / len(detections) if detections else None,
            smoke_failures=smokes,
            missing_heartbeats=missing,
        ),
        waiting,
        newest,
    )


def compare_health(
    updated: Measurement,
    control: Measurement,
    policy: RolloutPolicy,
    source: str,
) -> Health:
    waiting = updated.waiting + control.waiting
    violations = []
    a, b = updated.cohort, control.cohort
    if not waiting and (not a.robots or not b.robots):
        waiting.append("A health cohort has no robots")
    if not waiting:
        if a.p95_latency_ms is None or b.p95_latency_ms is None:
            waiting.append("Latency samples are unavailable")
        elif a.p95_latency_ms > b.p95_latency_ms * (1 + policy.max_latency_increase):
            violations.append("p95 inference latency exceeded the control limit")
        if a.error_rate is None or b.error_rate is None:
            waiting.append("Counter deltas are unavailable")
        elif a.error_rate > b.error_rate + policy.max_error_rate_increase:
            violations.append("Error rate exceeded the control limit")
        if a.detection_rate is None or b.detection_rate is None:
            waiting.append("Synthetic detection samples are unavailable")
        elif b.detection_rate - a.detection_rate > policy.max_detection_rate_drop:
            violations.append("Synthetic detection rate fell below the control limit")
        if a.smoke_failures > b.smoke_failures + policy.max_smoke_failures:
            violations.append("Smoke-test failures exceeded the control limit")
    return Health(
        updated=a,
        control=b,
        control_source="live" if source == "live" else "pre_rollout",
        violations=violations,
        waiting=waiting,
    )
