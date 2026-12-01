"""Reconstruct a completed simulator rollout from the controller audit feed."""

import time
from datetime import datetime
from typing import Any

import httpx


def read_json(client: httpx.Client, path: str, **options: Any) -> dict[str, Any]:
    # The Docker port forwarder can drop a reused HTTP connection under load.
    # Retry reads only. Rollout mutations have their own operation semantics.
    attempts = 4
    for attempt in range(attempts):
        try:
            response = client.get(path, **options)
        except httpx.TransportError:
            if attempt + 1 == attempts:
                raise
            time.sleep(0.2 * (attempt + 1))
        else:
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise TypeError(f"Expected a JSON object from {path}")
            return payload
    raise AssertionError("Read retry loop exhausted")


def fetch_audit(client: httpx.Client, rollout_id: str) -> list[dict[str, Any]]:
    after = 0
    events = []
    while True:
        page = read_json(
            client,
            f"/v1/rollouts/{rollout_id}/audit",
            params={"after": after, "limit": 1000, "include_observations": "true"},
        )
        for event in page["items"]:
            if event["rollout_id"] != rollout_id or event["id"] <= after:
                raise RuntimeError(
                    "Audit contains a foreign, repeated, or unordered event"
                )
            after = event["id"]
            events.append(event)
        cursor = page["next_after"]
        if cursor is None:
            return events
        if not page["items"] or cursor != after:
            raise RuntimeError("Audit response returned an inconsistent page cursor")


def reconstruct(
    events: list[dict[str, Any]], candidate: str, baseline: str
) -> dict[str, Any]:
    if not events or events[0]["event"] != "rollout_created":
        raise RuntimeError("Cannot reconstruct rollout without its creation event")
    starts = []
    completed = []
    candidate_assignments: dict[int, list[str]] = {}
    baseline_restores = []
    reached_candidate = set()
    for observation in events:
        name = observation["event"]
        stage = observation["stage_percent"]
        robot = observation["robot_id"]
        digest = observation["details"].get("digest")
        if name == "stage_started":
            starts.append(observation)
        if name == "stage_completed":
            completed.append(observation)
        if name == "target_assigned" and digest == candidate:
            candidate_assignments.setdefault(stage, []).append(robot)
        if name == "rollback_assigned" and digest == baseline:
            baseline_restores.append(robot)
        if name == "robot_observed" and digest == candidate:
            reached_candidate.add(robot)

    prior: set[str] = set()
    cumulative_by_stage = {}
    for stage, robot_ids in candidate_assignments.items():
        prior.update(robot_ids)
        cumulative_by_stage[str(stage)] = len(prior)
    return {
        "creation": events[0],
        "stages_started": starts,
        "stages_completed": completed,
        "candidate_assignments_by_stage": candidate_assignments,
        "candidate_assignment_counts": cumulative_by_stage,
        "candidate_reported_robot_ids": sorted(reached_candidate),
        "baseline_restore_assignments": baseline_restores,
        "terminal": events[-1],
    }


def timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value)


def verify_rollback(
    events: list[dict[str, Any]],
    reconstruction: dict[str, Any],
    canary: str,
    candidate: str,
    baseline: str,
) -> dict[str, Any]:
    [started] = [event for event in events if event["event"] == "rollback_started"]
    [completed] = [event for event in events if event["event"] == "rollback_completed"]
    [restore_command] = [
        event for event in events if event["event"] == "rollback_assigned"
    ]
    breach = timestamp(started["details"]["breach_at"])
    restored = timestamp(completed["details"]["restored_at"])
    if timestamp(completed["details"]["breach_at"]) != breach:
        raise RuntimeError("Rollback completion does not refer to the original breach")
    degraded_samples = [
        event
        for event in events
        if event["event"] == "robot_observed"
        and event["robot_id"] == canary
        and event["details"]["digest"] == candidate
        and event["details"]["health_summary"]["status"] == "degraded"
    ]
    bad_sample = min(
        degraded_samples, key=lambda event: timestamp(event["occurred_at"])
    )
    if (
        timestamp(bad_sample["occurred_at"]) != breach
        or bad_sample["details"]["health_summary"]["status_reason"]
        != "simulated_digest"
    ):
        raise RuntimeError(
            "The first accepted simulated health breach differs from audit"
        )
    [restored_sample] = [
        event
        for event in events
        if event["event"] == "robot_observed"
        and event["robot_id"] == canary
        and event["details"]["digest"] == baseline
        and event["details"]["health_summary"]["status"] == "healthy"
        and event["details"]["heartbeat_sequence"]
        > restore_command["details"]["after_sequence"]
        and timestamp(event["occurred_at"]) == restored
    ]
    elapsed = (restored - breach).total_seconds()
    if not 0 <= elapsed < 60:
        raise RuntimeError(f"Threshold breach to baseline report took {elapsed}s")
    if completed["details"]["seconds"] != elapsed:
        raise RuntimeError("Controller timing disagrees with its heartbeat evidence")
    if (
        reconstruction["candidate_assignments_by_stage"] != {5: [canary]}
        or reconstruction["candidate_reported_robot_ids"] != [canary]
        or reconstruction["baseline_restore_assignments"] != [canary]
    ):
        raise RuntimeError("Audit evidence shows deployment beyond the single canary")
    return {
        "breach_heartbeat": bad_sample,
        "rollback_decision": started,
        "baseline_assignment": restore_command,
        "restored_heartbeat": restored_sample,
        "rollback_completion": completed,
        "breach_to_restored_seconds": elapsed,
        "breach_to_controller_decision_seconds": (
            timestamp(started["occurred_at"]) - breach
        ).total_seconds(),
        "blast_radius": {
            "candidate_targeted": 1,
            "candidate_active": 1,
            "fleet_size": 20,
        },
    }
