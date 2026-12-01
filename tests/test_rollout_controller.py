"""Exercise durable rollout transitions through the operator and robot APIs."""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from services.controller.app import create_app as controller_app
from services.controller.config import ControllerSettings
from services.controller.engine import tick
from services.controller.worker import leadership
from services.registry.app import create_app as registry_app
from services.registry.config import Settings
from services.registry.models import Artifact, Base, DesiredState, RolloutMember
from services.registry.rollout_store import lock_changes

BASELINE = "sha256:" + "a" * 64
TARGET = "sha256:" + "b" * 64
UNAPPROVED = "sha256:" + "c" * 64
OPERATOR = {"Authorization": "Bearer rollout-test-operator"}
HEALTHY = {
    "status": "healthy",
    "safe_to_update": True,
    "inference_latency_ms": 10.0,
    "synthetic_detection_rate": 0.8,
    "error_count": 0,
    "smoke_test_failure_count": 0,
}


class Clock:
    current = datetime(2026, 12, 1, 16, tzinfo=UTC)

    @classmethod
    def now(cls, _zone: object = None) -> datetime:
        return cls.current


@dataclass
class Robot:
    id: str
    credential: str
    sequence: int = 0


@dataclass
class Platform:
    registry: TestClient
    controller: TestClient
    factory: sessionmaker[Session]

    def advance(self, seconds: float = 1) -> None:
        Clock.current += timedelta(seconds=seconds)

    def tick(self) -> None:
        with self.factory() as db:
            assert tick(db, Clock.current)

    def enroll(
        self,
        *,
        site: str = "east",
        platform: str = "Rover",
        window: dict[str, str] | None = None,
    ) -> Robot:
        response = self.registry.post(
            "/v1/robots",
            headers=OPERATOR,
            json={
                "platform": platform,
                "site": site,
                "hardware_profile": {},
                "cohort_labels": ["pilot"],
                "safe_update_window": window,
            },
        )
        assert response.status_code == 201, response.text
        return Robot(response.json()["robot"]["id"], response.json()["credential"])

    def heartbeat(
        self,
        robot: Robot,
        digest: str = BASELINE,
        *,
        expected: int = 200,
        retry: bool = False,
        fields: dict[str, Any] | None = None,
    ) -> None:
        robot.sequence += 0 if retry else 1
        response = self.registry.post(
            f"/v1/robots/{robot.id}/heartbeat",
            headers={"Authorization": f"Bearer {robot.credential}"},
            json={
                "sequence": robot.sequence,
                "agent_version": "0.6.0",
                "current_digest": digest,
                "health_summary": HEALTHY | (fields or {}),
            },
        )
        assert response.status_code == expected, response.text

    def post(
        self,
        *,
        scope: dict[str, str] | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        response = self.controller.post(
            "/v1/rollouts",
            headers=OPERATOR,
            json=payload(scope) | fields,
        )
        assert response.status_code == 201, response.text
        value: dict[str, Any] = response.json()
        return value

    def inspect(self, rollout_id: str) -> dict[str, Any]:
        response = self.controller.get(f"/v1/rollouts/{rollout_id}", headers=OPERATOR)
        assert response.status_code == 200, response.text
        value: dict[str, Any] = response.json()
        return value

    def events(self, rollout_id: str, **query: Any) -> list[dict[str, Any]]:
        response = self.controller.get(
            f"/v1/rollouts/{rollout_id}/audit",
            headers=OPERATOR,
            params={"limit": 1000} | query,
        )
        assert response.status_code == 200, response.text
        value: list[dict[str, Any]] = response.json()["items"]
        return value

    def action(self, rollout_id: str, action: str, *, expected: int = 200) -> str:
        response = self.controller.post(
            f"/v1/rollouts/{rollout_id}/{action}",
            headers=OPERATOR,
            json={"reason": "Controller test action"},
        )
        assert response.status_code == expected, response.text
        value: str = response.json().get(
            "status", response.json().get("error", {}).get("code")
        )
        return value

    def desired(self, robot: Robot) -> str | None:
        with self.factory() as db:
            state = db.get(DesiredState, UUID(robot.id))
            assert state is not None
            return state.target_digest

    def warm(self, robots: list[Robot]) -> None:
        for _ in range(2):
            self.advance()
            for robot in robots:
                self.heartbeat(robot)
            self.tick()


def payload(scope: dict[str, str] | None = None) -> dict[str, Any]:
    return {
        "selector": scope or {},
        "baseline_digest": BASELINE,
        "target_digest": TARGET,
        "policy": {
            "soak_seconds": 1,
            "stage_timeout_seconds": 25,
            "heartbeat_max_age_seconds": 10,
            "min_samples_per_robot": 2,
        },
    }


@pytest.fixture
def platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Platform]:
    Clock.current = datetime(2026, 12, 1, 16, tzinfo=UTC)
    monkeypatch.setattr("services.controller.api.datetime", Clock)
    monkeypatch.setattr("services.registry.api_v1.datetime", Clock)
    engine = create_engine(f"sqlite:///{tmp_path / 'rollout.sqlite'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        db.add_all(
            Artifact(
                digest=digest.removeprefix("sha256:"),
                name="detector",
                version=f"1.{version}.0",
                signing_key_id="e" * 64,
                bundle_sha256="f" * 64,
                size_bytes=20,
                state=state,
            )
            for version, (digest, state) in enumerate(
                [
                    (BASELINE, "approved"),
                    (TARGET, "approved"),
                    (UNAPPROVED, "evaluated"),
                ]
            )
        )
    database: dict[str, Any] = {
        "postgres_db": "test",
        "postgres_user": "test",
        "postgres_password": SecretStr("test"),
        "operator_api_key": SecretStr("rollout-test-operator"),
    }
    controller = controller_app(
        ControllerSettings(_env_file=None, **database), start_worker=False
    )
    registry = registry_app(
        Settings(
            _env_file=None,
            minio_root_user="test",
            minio_root_password=SecretStr("test"),
            **database,
        )
    )
    controller.state.session_factory = factory
    registry.state.session_factory = factory
    with (
        TestClient(registry) as registry_client,
        TestClient(controller) as control_client,
    ):
        yield Platform(registry_client, control_client, factory)
    engine.dispose()


def test_operator_approval_idempotency_and_scope_reservation(
    platform: Platform,
) -> None:
    east = platform.enroll()
    platform.enroll(site="west")
    controller = platform.controller
    assert controller.get("/readyz").status_code == 200
    assert controller.get("/v1/rollouts").status_code == 401
    proposed = payload({"site": "east", "platform": "Rover", "cohort": "pilot"})
    unapproved = controller.post(
        "/v1/rollouts", headers=OPERATOR, json=proposed | {"target_digest": UNAPPROVED}
    )
    assert unapproved.status_code == 409
    assert unapproved.json()["error"]["code"] == "rollout_artifact_not_approved"
    key = OPERATOR | {"Idempotency-Key": "test-east-rollout"}
    created = controller.post("/v1/rollouts", headers=key, json=proposed)
    assert created.status_code == 201, created.text
    rollout_id = created.json()["id"]
    assert (
        controller.post("/v1/rollouts", headers=key, json=proposed).json()["id"]
        == rollout_id
    )
    conflict = controller.post(
        "/v1/rollouts", headers=key, json=payload({"site": "west"})
    )
    assert conflict.json()["error"]["code"] == "rollout_replay_conflict"
    overlap = controller.post("/v1/rollouts", headers=OPERATOR, json=payload())
    assert overlap.json()["error"]["code"] == "rollout_overlap"
    manual = {"target_digest": TARGET, "set_by": "operator", "reason": "manual"}
    desired = f"/v1/robots/{east.id}/desired-state"
    assert (
        platform.registry.put(desired, headers=OPERATOR, json=manual).status_code == 409
    )
    assert platform.post(scope={"site": "west"})["status"] == "pending"
    assert platform.action(rollout_id, "abort") == "aborted"
    assert (
        platform.registry.put(desired, headers=OPERATOR, json=manual).status_code == 200
    )
    drift = controller.post("/v1/rollouts", headers=OPERATOR, json=proposed)
    assert drift.json()["error"]["code"] == "rollout_desired_conflict"
    assert (
        platform.action(rollout_id, "resume", expected=409) == "invalid_rollout_action"
    )


def test_controller_stages_post_assignment_samples_and_persists_restart(
    platform: Platform,
) -> None:
    robots = [platform.enroll(site=f"site-{index % 3 + 1}") for index in range(20)]
    row = platform.post(policy=payload()["policy"] | {"max_in_flight": 20})
    rollout_id = row["id"]
    assert [stage["target_count"] for stage in row["stages"]] == [1, 5, 20]
    platform.tick()
    assert platform.inspect(rollout_id)["status"] == "pending"
    platform.warm(robots)
    for n, percent in ((1, 5), (5, 25), (20, 100)):
        row = platform.inspect(rollout_id)
        assert row["stage_percent"] == percent
        assigned = [robot for robot in robots if platform.desired(robot) == TARGET]
        assert len(assigned) == n
        # Every tick starts a fresh DB session and reconstructs the active stage.
        platform.tick()
        assert platform.inspect(rollout_id)["stage_percent"] == percent
        for repeat in range(2):
            platform.advance()
            for robot in robots:
                platform.heartbeat(robot, TARGET if robot in assigned else BASELINE)
            platform.tick()
            if repeat == 0:
                detail = platform.inspect(rollout_id)
                assert detail["stage_percent"] == percent
                assert detail["health"]["waiting"]
    detail = platform.inspect(rollout_id)
    assert detail["status"] == "succeeded"
    assert detail["health"]["control_source"] == "pre_rollout"
    assert detail["health"]["control"]["samples"] == 40
    assert detail["versions"] == [{"digest": TARGET, "robots": 20}]
    events = platform.events(rollout_id)
    assignments = [event for event in events if event["event"] == "target_assigned"]
    assert len({a["robot_id"] for a in assignments}) == len(assignments) == 20
    assert sum(a["stage_percent"] == 25 for a in assignments) == 4
    changes = platform.events(
        rollout_id, include_observations="false", recent="true", limit=2
    )
    assert [event["event"] for event in changes] == [
        "rollout_succeeded",
        "stage_completed",
    ]


def test_dispatch_backpressure_waits_for_a_fresh_target_confirmation(
    platform: Platform,
) -> None:
    robots = [platform.enroll() for _ in range(3)]
    row = platform.post(policy=payload()["policy"] | {"stages": [100]})
    assert row["policy"]["max_in_flight"] == 2
    platform.warm(robots)
    assigned = [robot for robot in robots if platform.desired(robot) == TARGET]
    assert len(assigned) == 2
    [queued] = [robot for robot in robots if robot not in assigned]

    # Neither a replay nor a target report at the command's timestamp clears a slot.
    platform.heartbeat(assigned[0], TARGET, retry=True, expected=409)
    platform.heartbeat(assigned[0], TARGET)
    platform.tick()
    assert platform.desired(queued) is None

    platform.advance()
    platform.heartbeat(assigned[1])
    platform.tick()
    assert platform.desired(queued) is None

    platform.heartbeat(assigned[0], TARGET)
    platform.tick()
    assert platform.desired(queued) == TARGET
    events = platform.events(row["id"], include_observations="false")
    assert [a["robot_id"] for a in events if a["event"] == "target_assigned"][
        -1
    ] == queued.id


def test_fari_window_and_flag_defer_and_operator_can_pause_resume(
    platform: Platform,
) -> None:
    fari = platform.enroll(
        platform="Fari",
        window={
            "start": (Clock.current + timedelta(seconds=5)).isoformat(),
            "end": (Clock.current + timedelta(minutes=1)).isoformat(),
        },
    )
    row = platform.post(scope={"platform": "Fari"})
    rollout_id = row["id"]
    assert platform.action(rollout_id, "pause") == "paused"
    platform.warm([fari])
    assert platform.desired(fari) is None
    assert platform.action(rollout_id, "resume") == "pending"
    platform.tick()
    assert platform.inspect(rollout_id)["status"] == "running"
    assert platform.desired(fari) is None
    platform.advance(4)
    platform.heartbeat(fari, fields={"safe_to_update": False})
    platform.tick()
    assert platform.desired(fari) is None
    platform.heartbeat(fari)
    platform.tick()
    assert platform.desired(fari) == TARGET
    assert platform.action(rollout_id, "abort") == "rolling_back"
    platform.advance()
    platform.heartbeat(fari)
    platform.tick()
    assert platform.inspect(rollout_id)["status"] == "aborted"


def test_audit_first_breach_and_post_restore_confirmation(platform: Platform) -> None:
    robots = [platform.enroll() for _ in range(3)]
    rollout_id = platform.post()["id"]
    platform.warm(robots)
    [canary] = [robot for robot in robots if platform.desired(robot) == TARGET]
    platform.advance()
    breach = Clock.current
    platform.heartbeat(
        canary,
        TARGET,
        fields={
            "status": "degraded",
            "status_reason": "simulated_digest",
            "camera_payload": "must not enter audit",
        },
    )
    platform.heartbeat(canary, TARGET, retry=True, expected=409)
    platform.advance()
    platform.tick()
    command_at = Clock.current
    assert platform.inspect(rollout_id)["status"] == "rolling_back"
    assert platform.desired(canary) == BASELINE
    # A later sequence with a pre-command receipt does not prove restoration.
    Clock.current = command_at - timedelta(milliseconds=500)
    platform.heartbeat(canary)
    Clock.current = command_at + timedelta(seconds=1)
    platform.tick()
    assert platform.inspect(rollout_id)["status"] == "rolling_back"
    platform.heartbeat(canary, fields={"status": "degraded"})
    platform.tick()
    assert platform.inspect(rollout_id)["status"] == "rolling_back"
    platform.heartbeat(canary)
    platform.tick()
    detail = platform.inspect(rollout_id)
    assert detail["status"] == "rolled_back"
    events = platform.events(rollout_id)
    [signal] = [
        event
        for event in events
        if event["event"] == "robot_observed" and event["details"]["digest"] == TARGET
    ]
    assert signal["robot_id"] == canary.id
    assert "camera_payload" not in signal["details"]["health_summary"]
    [decision] = [event for event in events if event["event"] == "rollback_started"]
    assert datetime.fromisoformat(decision["details"]["breach_at"]) == breach
    assert decision["details"]["breach_sample"]["robot_id"] == canary.id
    assert decision["details"]["breach_sample"]["heartbeat_sequence"] == 3
    [complete] = [event for event in events if event["event"] == "rollback_completed"]
    assert complete["details"]["seconds"] == 2
    assert complete["details"]["ever_candidate_count"] == 1
    [confirmed] = complete["details"]["confirmations"]
    assert confirmed["robot_id"] == canary.id and confirmed["heartbeat_sequence"] == 6
    assert [
        event["robot_id"] for event in events if event["event"] == "rollback_assigned"
    ] == [canary.id]
    with platform.factory() as db:
        state = db.get(RolloutMember, (UUID(rollout_id), UUID(canary.id)))
        assert state is not None and state.rollback_after_sequence == 3


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"inference_latency_ms": 20.0}, "p95 inference latency"),
        ({"synthetic_detection_rate": 0.4}, "Synthetic detection rate"),
        ({"smoke_test_failure_count": 1}, "smoke-test failure"),
    ],
)
def test_policy_breaches_reverse_commands(
    platform: Platform, fields: dict[str, Any], reason: str
) -> None:
    robots = [platform.enroll() for _ in range(3)]
    rollout_id = platform.post()["id"]
    platform.warm(robots)
    [canary] = [robot for robot in robots if platform.desired(robot) == TARGET]
    for _ in range(2):
        platform.advance()
        for robot in robots:
            updated = robot == canary
            platform.heartbeat(
                robot,
                TARGET if updated else BASELINE,
                fields=fields if updated else None,
            )
        platform.tick()
    result = platform.inspect(rollout_id)
    assert result["status"] == "rolling_back"
    assert reason in result["reason"]


def test_missing_updated_robot_heartbeat_triggers_only_assigned_rollback(
    platform: Platform,
) -> None:
    robots = [platform.enroll() for _ in range(3)]
    rollout_id = platform.post()["id"]
    platform.warm(robots)
    platform.advance(11)
    platform.tick()
    result = platform.inspect(rollout_id)
    assert result["status"] == "rolling_back"
    assert "heartbeat loss" in result["reason"]
    assert (
        len(
            [
                e
                for e in platform.events(rollout_id)
                if e["event"] == "rollback_assigned"
            ]
        )
        == 1
    )


def test_postgres_leadership_passes_after_disconnect_and_writes_serialize() -> None:
    url = os.environ.get("REGISTRY_TEST_DATABASE_URL")
    if not url:
        pytest.skip("REGISTRY_TEST_DATABASE_URL is not set")
    engine = create_engine(url)
    with engine.connect() as first, engine.connect() as second:
        with leadership(first) as elected:
            assert elected and not first.in_transaction()
            with leadership(second) as passive:
                assert not passive and not second.in_transaction()
            with Session(first) as writer, Session(second) as competing:
                assert lock_changes(writer)
                assert not lock_changes(competing, wait=False)
                competing.rollback()
                writer.commit()
                assert lock_changes(competing, wait=False)
                competing.commit()
            # Lose the server session without an explicit advisory unlock.
            first.invalidate()
        with leadership(second) as successor:
            assert successor and not second.in_transaction()
            assert second.scalar(select(1)) == 1
    engine.dispose()
