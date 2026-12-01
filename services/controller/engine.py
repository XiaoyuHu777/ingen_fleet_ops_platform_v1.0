"""Reconcile one persisted rollout phase inside a serialized database transaction."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agent.settings import in_window
from services.controller.health import (
    Measurement,
    Sample,
    at_utc,
    compare_health,
    measure,
)
from services.controller.schemas import CohortHealth, RolloutPolicy
from services.registry.models import (
    Artifact,
    DesiredState,
    Enrollment,
    ReportedState,
    Robot,
    Rollout,
    RolloutAudit,
    RolloutMember,
    RolloutStage,
)
from services.registry.rollout_store import ACTIVE_ROLLOUTS, lock_changes
from services.registry.schemas import DailySafeUpdateWindow, SafeUpdateWindow

WINDOW = TypeAdapter(SafeUpdateWindow | DailySafeUpdateWindow | None)


@dataclass
class Breach:
    at: datetime
    reason: str
    sample: Sample | None = None


@dataclass
class MemberState:
    member: RolloutMember
    robot: Robot
    reported: ReportedState
    desired: DesiredState
    enrolled: bool


def members(db: Session, rollout_id: UUID) -> list[MemberState]:
    enrolled = (
        select(Enrollment.token_hash)
        .where(Enrollment.robot_id == Robot.id, Enrollment.revoked_at.is_(None))
        .exists()
    )
    query = (
        select(RolloutMember, Robot, ReportedState, DesiredState, enrolled)
        .join(Robot, Robot.id == RolloutMember.robot_id)
        .join(ReportedState, ReportedState.robot_id == Robot.id)
        .join(DesiredState, DesiredState.robot_id == Robot.id)
        .where(RolloutMember.rollout_id == rollout_id)
        .order_by(RolloutMember.position)
    )
    return [MemberState(*row) for row in db.execute(query)]


def stages(db: Session, rollout_id: UUID) -> list[RolloutStage]:
    return list(
        db.scalars(
            select(RolloutStage)
            .where(RolloutStage.rollout_id == rollout_id)
            .order_by(RolloutStage.index)
        )
    )


def approved_artifacts(db: Session, rollout: Rollout) -> set[str]:
    rows = db.scalars(
        select(Artifact)
        .where(Artifact.digest.in_([rollout.baseline_digest, rollout.target_digest]))
        .order_by(Artifact.digest)
        .with_for_update()
    )
    return {row.digest for row in rows if row.state == "approved"}


def fresh(sample: Sample, now: datetime, threshold: float) -> bool:
    return (now - sample.at).total_seconds() <= threshold


class Reconciler:
    def __init__(self, db: Session, row: Rollout, now: datetime) -> None:
        self.db = db
        self.row = row
        self.now = now
        self.policy = RolloutPolicy.model_validate(row.policy)
        self.members = members(db, row.id)
        self.stages = stages(db, row.id)
        self.latest = {
            state.member.robot_id: sample
            for state in self.members
            if (sample := Sample.from_report(state.reported)) is not None
        }
        self.target = f"sha256:{row.target_digest}"
        self.baseline = f"sha256:{row.baseline_digest}"

    @property
    def stage(self) -> RolloutStage | None:
        return self.stages[self.row.stage_index] if self.row.stage_index >= 0 else None

    def event(
        self, event: str, details: dict[str, Any], robot_id: UUID | None = None
    ) -> None:
        stage = self.stage
        self.db.add(
            RolloutAudit(
                rollout_id=self.row.id,
                event=event,
                stage_percent=stage.percent if stage else None,
                robot_id=robot_id,
                details=details,
                occurred_at=self.now,
            )
        )

    def status(self, status: str, reason: str | None = None) -> None:
        self.row.status, self.row.reason, self.row.updated_at = status, reason, self.now

    def observations(self, since: datetime) -> dict[UUID, list[Sample]]:
        grouped: dict[UUID, list[Sample]] = defaultdict(list)
        query = (
            select(RolloutAudit)
            .where(
                RolloutAudit.rollout_id == self.row.id,
                RolloutAudit.event == "robot_observed",
                RolloutAudit.occurred_at >= since,
            )
            .order_by(RolloutAudit.sequence)
        )
        for row in self.db.scalars(query):
            sample = Sample.from_audit(row)
            grouped[sample.robot_id].append(sample)
        return grouped

    def pending(self) -> None:
        waiting_seconds = (
            self.policy.heartbeat_max_age_seconds * self.policy.min_samples_per_robot
        )
        observations = self.observations(
            max(
                at_utc(self.row.created_at),
                self.now - timedelta(seconds=waiting_seconds),
            )
        )
        baseline = measure(
            self.latest_ids(self.members),
            observations,
            self.latest,
            self.baseline,
            self.policy,
            self.now,
        )
        if baseline.waiting:
            self.save_health(
                Measurement(CohortHealth(robots=0, samples=0), [], None),
                baseline,
                "live",
            )
            if self.expired():
                self.pause("Timed out waiting for fresh, healthy baseline evidence")
            return
        self.row.baseline_health = baseline.cohort.model_dump(mode="json")
        self.event(
            "baseline_captured",
            {
                "health": self.row.baseline_health,
                "reason": "Freeze control before any update",
            },
        )
        self.start_stage()
        self.dispatch(self.members[: self.stages[0].target_count])

    @staticmethod
    def latest_ids(states: list[MemberState]) -> list[UUID]:
        return [state.member.robot_id for state in states]

    def start_stage(self) -> None:
        self.row.stage_index += 1
        stage = self.stage
        assert stage is not None
        stage.started_at = self.now
        self.row.deadline_at = self.now + timedelta(
            seconds=self.policy.stage_timeout_seconds
        )
        self.row.health = None
        self.status("running")
        self.event(
            "stage_started",
            {
                "target_count": stage.target_count,
                "bake_seconds": stage.bake_seconds,
                "reason": (
                    "Previous stage passed"
                    if stage.index
                    else "Approved healthy baseline"
                ),
            },
        )

    def assign(self, state: MemberState, sample: Sample) -> None:
        stage = self.stage
        assert stage is not None
        member = state.member
        member.assigned_stage = stage.percent
        member.assigned_at = self.now
        member.assigned_after_sequence = sample.sequence
        member.assigned_smoke_count = sample.smoke
        self.write_desired(state, self.target, f"stage {stage.percent}%")
        self.event(
            "target_assigned",
            {
                "digest": self.target,
                "previous_digest": sample.digest,
                "after_sequence": sample.sequence,
                "reason": "Fresh healthy heartbeat and safe update window",
            },
            member.robot_id,
        )

    def acknowledged(self, member: RolloutMember) -> bool:
        sample = self.latest.get(member.robot_id)
        return (
            sample is not None
            and member.assigned_at is not None
            and member.assigned_after_sequence is not None
            and sample.digest == self.target
            and sample.sequence > member.assigned_after_sequence
            and sample.at > at_utc(member.assigned_at)
            and fresh(sample, self.now, self.policy.heartbeat_max_age_seconds)
        )

    def dispatch(self, states: list[MemberState]) -> None:
        pending = sum(
            state.member.assigned_stage is not None
            and not self.acknowledged(state.member)
            for state in states
        )
        available = self.policy.max_in_flight - pending
        if available <= 0:
            return
        for state in states:
            member = state.member
            if member.assigned_stage is not None or not state.enrolled:
                continue
            sample = self.latest.get(member.robot_id)
            if (
                sample is None
                or not fresh(sample, self.now, self.policy.heartbeat_max_age_seconds)
                or sample.digest != self.baseline
                or sample.summary.get("status") != "healthy"
                or sample.summary.get("safe_to_update") is not True
            ):
                continue
            window = WINDOW.validate_python(state.robot.safe_update_window)
            if state.robot.platform.casefold() == "fari" and window is None:
                continue
            if in_window(window, self.now):
                self.assign(state, sample)
                available -= 1
                if available == 0:
                    return

    def write_desired(self, state: MemberState, digest: str, reason: str) -> None:
        state.member.assigned_digest = digest
        state.desired.target_digest = digest
        state.desired.set_by = f"rollout:{self.row.id}"
        state.desired.reason = reason
        state.desired.set_at = self.now

    def save_health(
        self, updated: Measurement, control: Measurement, source: str
    ) -> None:
        health = compare_health(updated, control, self.policy, source).model_dump(
            mode="json"
        )
        if health != self.row.health:
            self.row.health = health
            self.row.updated_at = self.now

    def hard_breach(
        self, cohort: list[MemberState], observations: dict[UUID, list[Sample]]
    ) -> Breach | None:
        breaches: list[Breach] = []
        stale = []
        max_age = timedelta(seconds=self.policy.heartbeat_max_age_seconds)
        assigned_count = 0
        for state in cohort:
            member = state.member
            if member.assigned_at is None or member.assigned_after_sequence is None:
                continue
            assigned_count += 1
            assigned_at = at_utc(member.assigned_at)
            latest = self.latest.get(member.robot_id)
            last_seen = (
                max(assigned_at, latest.at) if latest is not None else assigned_at
            )
            if self.now - last_seen > max_age:
                stale.append(last_seen + max_age)
            smoke = member.assigned_smoke_count
            smoke_increase = 0
            for sample in observations.get(member.robot_id, []):
                if (
                    sample.sequence <= member.assigned_after_sequence
                    or sample.at < assigned_at
                ):
                    continue
                reason = sample.summary.get("status_reason")
                if sample.summary.get("status") in ("degraded", "unhealthy") and (
                    sample.digest == self.target or reason == "smoke_test"
                ):
                    breaches.append(
                        Breach(
                            sample.at,
                            "Robot reported degraded after assignment",
                            sample,
                        )
                    )
                    break
                current = sample.smoke
                if current is not None:
                    if smoke is not None:
                        smoke_increase += max(0, current - smoke)
                    smoke = current
                    if smoke_increase > self.policy.max_smoke_failures:
                        breaches.append(
                            Breach(
                                sample.at,
                                "Robot smoke-test failure limit exceeded",
                                sample,
                            )
                        )
                        break
        if (
            assigned_count
            and len(stale) / assigned_count > self.policy.max_missing_heartbeat_fraction
        ):
            first_excess = int(
                assigned_count * self.policy.max_missing_heartbeat_fraction
            )
            breaches.append(
                Breach(
                    sorted(stale)[first_excess],
                    "Updated cohort heartbeat loss exceeded limit",
                )
            )
        return min(breaches, key=lambda breach: breach.at) if breaches else None

    def running(self, *, paused: bool = False) -> None:
        stage = self.stage
        assert stage is not None and stage.started_at is not None
        updated, control = (
            self.members[: stage.target_count],
            self.members[stage.target_count :],
        )
        started = at_utc(stage.started_at)
        observations = self.observations(started)
        updated_samples = {}
        for state in updated:
            member = state.member
            if member.assigned_after_sequence is not None:
                assigned_at = (
                    at_utc(member.assigned_at) if member.assigned_at else started
                )
                updated_samples[member.robot_id] = [
                    sample
                    for sample in observations.get(member.robot_id, [])
                    if sample.sequence > member.assigned_after_sequence
                    and sample.at >= assigned_at
                ]
        a = measure(
            self.latest_ids(updated),
            updated_samples,
            self.latest,
            self.target,
            self.policy,
            self.now,
        )
        if control:
            b = measure(
                self.latest_ids(control),
                observations,
                self.latest,
                self.baseline,
                self.policy,
                self.now,
            )
            source = "live"
        else:
            assert self.row.baseline_health is not None
            b = Measurement(
                CohortHealth.model_validate(self.row.baseline_health), [], None
            )
            source = "pre_rollout"
        self.save_health(a, b, source)
        assigned_times = [
            at_utc(state.member.assigned_at)
            for state in updated
            if state.member.assigned_at is not None
        ]
        earliest_assignment = min(assigned_times, default=started)
        history = (
            self.observations(earliest_assignment)
            if earliest_assignment < started
            else observations
        )
        breach = self.hard_breach(updated, history)
        if breach:
            self.rollback(breach.reason, breach.at, sample=breach.sample)
            return
        assert self.row.health is not None
        if self.row.health["violations"]:
            reason = "; ".join(self.row.health["violations"])
            breach_at = max(
                sample
                for sample in (a.last_sample_at, b.last_sample_at)
                if sample is not None
            )
            self.rollback(reason, breach_at)
            return
        if paused:
            return
        if self.expired():
            if any(state.member.assigned_at is not None for state in self.members):
                self.rollback(
                    "Stage timed out before safe convergence and sufficient health",
                    self.now,
                )
            else:
                self.pause("Stage timed out before any eligible robot was assigned")
            return
        self.dispatch(updated)
        has_target = all(
            any(
                sample.digest == self.target
                and sample.summary.get("status") == "healthy"
                for sample in updated_samples.get(state.member.robot_id, [])
            )
            for state in updated
        )
        if has_target and stage.bake_started_at is None:
            stage.bake_started_at = self.now
            self.event(
                "bake_started",
                {"target_count": stage.target_count, "health": self.row.health},
            )
        if (
            stage.bake_started_at is not None
            and (self.now - at_utc(stage.bake_started_at)).total_seconds()
            >= stage.bake_seconds
            and not self.row.health["waiting"]
        ):
            stage.completed_at, stage.result = self.now, "passed"
            self.event(
                "stage_completed",
                {
                    "reason": "Bake and health criteria passed",
                    "health": self.row.health,
                },
            )
            if stage.index == len(self.stages) - 1:
                self.status("succeeded")
                self.event(
                    "rollout_succeeded",
                    {"reason": "All stages passed", "health": self.row.health},
                )
            else:
                self.start_stage()
                following = self.stage
                assert following is not None
                self.dispatch(self.members[: following.target_count])

    def expired(self) -> bool:
        return self.now >= at_utc(self.row.deadline_at)

    def pause(self, reason: str) -> None:
        self.row.paused_at = self.now
        self.status("paused", reason)
        self.event("rollout_paused", {"reason": reason, "health": self.row.health})

    def resume(self, reason: str) -> None:
        assert self.row.paused_at is not None
        paused_at = at_utc(self.row.paused_at)
        if at_utc(self.row.deadline_at) <= paused_at:
            self.row.deadline_at = self.now + timedelta(
                seconds=self.policy.stage_timeout_seconds
            )
        else:
            self.row.deadline_at = at_utc(self.row.deadline_at) + (self.now - paused_at)
        self.row.paused_at = None
        self.status("running" if self.stage else "pending", reason)
        self.event("rollout_resumed", {"reason": reason, "health": self.row.health})

    def rollback(
        self,
        reason: str,
        at: datetime,
        *,
        sample: Sample | None = None,
        outcome: Literal["aborted", "rolled_back"] = "rolled_back",
    ) -> None:
        if not any(state.member.assigned_at is not None for state in self.members):
            self.status("aborted", reason)
            self.event("rollout_aborted", {"reason": reason, "health": self.row.health})
            return
        self.row.breach_at = at
        self.row.rollback_outcome = outcome
        self.status("rolling_back", reason)
        stage = self.stage
        if stage and stage.result is None:
            stage.result = "failed"
            stage.completed_at = self.now
        self.event(
            "rollback_started",
            {
                "reason": reason,
                "breach_at": at.isoformat(),
                "health": self.row.health,
                "outcome": outcome,
                "breach_sample": self.proof(sample) if sample else None,
            },
            sample.robot_id if sample else None,
        )
        self.restore()

    @staticmethod
    def proof(sample: Sample) -> dict[str, Any]:
        return {
            "robot_id": str(sample.robot_id),
            "digest": sample.digest,
            "heartbeat_sequence": sample.sequence,
            "observed_at": sample.at.isoformat(),
            "health_summary": sample.summary,
        }

    def restore(self) -> None:
        assigned = [
            state for state in self.members if state.member.assigned_at is not None
        ]
        if self.row.baseline_digest not in approved_artifacts(self.db, self.row):
            reason = "Cannot assign rollback because the baseline is no longer approved"
            if self.row.reason != reason:
                self.status("rolling_back", reason)
                self.event(
                    "rollback_blocked", {"reason": reason, "health": self.row.health}
                )
            return
        for state in assigned:
            member = state.member
            if member.rollback_after_sequence is None:
                member.rollback_after_sequence = state.reported.heartbeat_sequence
                member.rollback_requested_at = self.now
                self.write_desired(state, self.baseline, "restore approved baseline")
                self.event(
                    "rollback_assigned",
                    {
                        "digest": self.baseline,
                        "after_sequence": member.rollback_after_sequence,
                        "reason": "Restore assigned robot to the approved baseline",
                    },
                    member.robot_id,
                )
        restored = []
        for state in assigned:
            sample = self.latest.get(state.member.robot_id)
            watermark = state.member.rollback_after_sequence
            requested_at = state.member.rollback_requested_at
            if (
                sample is not None
                and watermark is not None
                and requested_at is not None
                and sample.at >= at_utc(requested_at)
                and sample.sequence > watermark
                and sample.digest == self.baseline
                and sample.summary.get("status") == "healthy"
                and fresh(sample, self.now, self.policy.heartbeat_max_age_seconds)
            ):
                restored.append(sample)
        if len(restored) != len(assigned):
            return
        completion = max(sample.at for sample in restored)
        self.row.rollback_completed_at = completion
        assert self.row.breach_at is not None and self.row.rollback_outcome is not None
        breach_at = at_utc(self.row.breach_at)
        candidate_count = (
            self.db.scalar(
                select(func.count(func.distinct(RolloutAudit.robot_id))).where(
                    RolloutAudit.rollout_id == self.row.id,
                    RolloutAudit.event == "robot_observed",
                    RolloutAudit.details["digest"].as_string() == self.target,
                )
            )
            or 0
        )
        self.status(self.row.rollback_outcome, self.row.reason)
        self.event(
            "rollback_completed",
            {
                "breach_at": breach_at.isoformat(),
                "restored_at": completion.isoformat(),
                "seconds": (completion - breach_at).total_seconds(),
                "ever_candidate_count": candidate_count,
                "restored_count": len(assigned),
                "confirmations": [self.proof(sample) for sample in restored],
                "reason": "All assigned robots reported a healthy baseline",
                "health": self.row.health,
            },
        )

    def reconcile(self) -> None:
        if self.row.status == "rolling_back":
            self.restore()
            return
        available = approved_artifacts(self.db, self.row)
        if self.row.target_digest not in available:
            self.rollback("Target artifact is no longer approved", self.now)
        elif self.row.baseline_digest not in available:
            if self.row.status != "paused":
                self.pause("Baseline artifact is no longer approved")
        elif self.row.status == "pending":
            self.pending()
        elif self.row.status == "running" or (
            self.row.status == "paused" and self.stage
        ):
            self.running(paused=self.row.status == "paused")


def tick(db: Session, now: datetime | None = None) -> bool:
    if not lock_changes(db, wait=False):
        db.rollback()
        return False
    rows = list(
        db.scalars(
            select(Rollout)
            .where(Rollout.status.in_(ACTIVE_ROLLOUTS))
            .order_by(Rollout.created_at)
        )
    )
    for row in rows:
        Reconciler(db, row, now or datetime.now(UTC)).reconcile()
    db.commit()
    return True
