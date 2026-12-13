"""Cross-check the saved capstone trials offline with Python 3.11."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "demo-evidence"


def read(path):
    return json.loads(path.read_bytes())


def require(condition, description):
    if not condition:
        raise ValueError(description)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(trial):
    folder = ROOT / trial
    data = read(folder / f"{trial}.json")
    flow = [json.loads(row) for row in (folder / "flow.jsonl").read_text().splitlines()]
    rollout = data["rollout"]
    audit = data["audit"]
    require(data["scenario"] == trial, "Wrong scenario")
    require(data["fault_injection"]["loss_percent"] == 10, "Unexpected link profile")
    require(len(data["fault_injection"]["final_qdisc"]) == 20, "Missing link records")
    expected = [
        "signed_artifact_published",
        "inference_completed",
        "evaluation_gate",
        "operator_approved",
    ]
    for role in ("baseline", "candidate"):
        manifest = ROOT / f"{role}-manifest.json"
        artifact = data["fixture_setup"]["artifacts"][role]
        evidence = read(folder / f"{role}-evidence.json")
        rows = [item for item in flow if item.get("artifact") == role]
        require([row["event"] for row in rows] == expected, f"Invalid flow for {role}")
        sha = digest(manifest)
        require(all(row["digest"] == sha for row in rows), "Unexpected flow digest")
        require(
            sha == artifact["digest"] == evidence["artifact_digest"]
            and read(manifest)["provenance"]["git_commit"]
            == data["build"]["source_revision"]
            and "sha256:" + sha
            == rollout["baseline_digest" if role == "baseline" else "target_digest"],
            "Manifest identity mismatch",
        )
        require(
            digest(folder / f"{role}-report.json")
            == evidence["report_sha256"]
            == rows[1]["report_sha256"]
            and evidence["overall"]["images"] == 140
            and len(evidence["slices"]) == 7,
            "Missing evaluation inputs or inconsistent report",
        )
        require(
            rows[2]["passed"]
            and data["fixture_setup"]["gate_decisions"][role]["passed"]
            and rows[3]["state"] == artifact["state"] == "approved",
            "Missing gate pass or approval",
        )
    require(
        all(row["rollout_id"] == rollout["id"] for row in audit), "Foreign audit row"
    )
    ids = [row["id"] for row in audit]
    require(ids == sorted(set(ids)), "Unordered or repeated audit event")
    states = data["final_registry_robot_states"]
    target = rollout["target_digest"]
    baseline = rollout["baseline_digest"]
    final = target if trial == "healthy" else baseline
    require(
        target != baseline
        and len(states) == 20
        and all(
            state["current_digest"] == state["target_digest"] == final
            and state["health_summary"]["status"] == "healthy"
            for state in states.values()
        ),
        "Final heartbeats disagree",
    )
    assigned = [row for row in audit if row["event"] == "target_assigned"]
    active = {
        row["robot_id"]
        for row in audit
        if row["event"] == "robot_observed" and row["details"]["digest"] == target
    }
    if trial == "healthy":
        restart = data["controller_restart"]
        require(
            [row["stage_percent"] for row in assigned] == [5] + [25] * 4 + [100] * 15
            and {row["robot_id"] for row in assigned} == active == set(states)
            and restart["before"]["targeted_robot_ids"]
            == restart["after"]["targeted_robot_ids"]
            and len(restart["before"]["targeted_robot_ids"]) == 5
            and restart["before"]["rollout_id"]
            == restart["after"]["rollout_id"]
            == rollout["id"]
            and restart["container_started_at_before"]
            != restart["container_started_at_after"]
            and audit[0]["event"] == "rollout_created"
            and audit[-1]["event"] == "rollout_succeeded",
            "Unexpected progression or restart",
        )
        start, end = audit[0], audit[-1]
        reported, limit = data["created_to_terminal_seconds"], 600
    else:
        require(
            len(assigned) == 1
            and active == {assigned[0]["robot_id"]}
            and assigned[0]["stage_percent"] == 5,
            "Canary was exceeded",
        )
        [restore] = [row for row in audit if row["event"] == "rollback_assigned"]
        observations = [
            row
            for row in audit
            if row["event"] == "robot_observed" and row["robot_id"] in active
        ]
        start = next(
            row
            for row in observations
            if row["details"]["digest"] == target
            and row["details"]["health_summary"]["status"] == "degraded"
        )
        end = next(
            row
            for row in observations
            if row["details"]["digest"] == baseline
            and row["details"]["health_summary"]["status"] == "healthy"
            and row["details"]["heartbeat_sequence"]
            > restore["details"]["after_sequence"]
            and row["id"] > restore["id"]
        )
        require(
            audit[-1]["event"] == "rollback_completed"
            and data["rollback"]["baseline_downloads_after_candidate_activation"] == 0,
            "Missing cached recovery",
        )
        reported, limit = data["rollback"]["breach_to_restored_seconds"], 60
    elapsed = (
        datetime.fromisoformat(end["occurred_at"])
        - datetime.fromisoformat(start["occurred_at"])
    ).total_seconds()
    require(
        0 <= elapsed == reported < limit,
        "Elapsed time disagrees with the audit or exceeds the limit",
    )
    print(f"{trial}: {elapsed:.3f} s, {len(active)}/20 ran candidate, 20/20 healthy")


if __name__ == "__main__":
    for scenario in ("healthy", "rollback"):
        verify(scenario)
