"""Exercise persisted rollouts against disposable Registry and Controller services."""

import argparse
import os
import re
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from sim.fleet import assign, enroll, publish, wait_for_heartbeats, wait_for_target
from sim.rollout_audit import (
    fetch_audit,
    read_json,
    reconstruct,
    timestamp,
    verify_rollback,
)
from sim.runtime import (
    ROOT,
    Faults,
    Robot,
    Runtime,
    fresh_stack_environment,
    write_json,
)

POLL_SECONDS = 0.4


def wait_for_controller(client: httpx.Client, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if client.get("/readyz").is_success:
                return
        except httpx.TransportError:
            pass
        time.sleep(POLL_SECONDS)
    raise TimeoutError("Controller did not become ready")


def robot_states(
    registry: httpx.Client, robots: list[Robot], cohort: str
) -> dict[str, dict[str, Any]]:
    rows = read_json(registry, "/v1/robots", params={"cohort": cohort, "limit": 100})
    by_id = {row["id"]: row for row in rows["items"]}
    return {
        robot.robot_id: {
            "service": robot.service,
            "site": robot.site,
            "target_digest": by_id[robot.robot_id]["desired_state"]["target_digest"],
            **by_id[robot.robot_id]["reported_state"],
        }
        for robot in robots
    }


def safe_trial_snapshot(
    rollout: dict[str, Any], rows: dict[str, dict[str, Any]], candidate: str
) -> dict[str, Any]:
    return {
        "rollout_id": rollout["id"],
        "status": rollout["status"],
        "stage_percent": rollout["stage_percent"],
        "targeted_robot_ids": [
            robot_id
            for robot_id, row in rows.items()
            if row["target_digest"] == candidate
        ],
        "candidate_reported_robot_ids": [
            robot_id
            for robot_id, row in rows.items()
            if row["current_digest"] == candidate
        ],
    }


def controller_started_at(runtime: Runtime) -> str:
    container = runtime.call("ps", "-q", "controller", capture=True).strip()
    result = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.StartedAt}}", container],
        cwd=runtime.directory,
        env=runtime.env,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()


def restart_in_stage_two(
    client: httpx.Client,
    registry: httpx.Client,
    runtime: Runtime,
    robots: list[Robot],
    cohort: str,
    candidate: str,
    before: dict[str, Any],
) -> dict[str, Any]:
    prior_start = controller_started_at(runtime)
    runtime.call("stop", "--timeout", "1", "controller")
    stopped_at = datetime.now(UTC).isoformat()
    downtime_start = time.monotonic()
    time.sleep(3)
    runtime.call("start", "controller")
    wait_for_controller(client)
    ready_at = datetime.now(UTC).isoformat()
    downtime = round(time.monotonic() - downtime_start, 3)
    persisted = read_json(client, f"/v1/rollouts/{before['rollout_id']}")
    after = safe_trial_snapshot(
        persisted, robot_states(registry, robots, cohort), candidate
    )
    restarted_at = controller_started_at(runtime)
    if prior_start == restarted_at:
        raise RuntimeError("Docker did not restart the Controller process")
    if (
        after["rollout_id"] != before["rollout_id"]
        or after["status"] != "running"
        or after["stage_percent"] != 25
        or after["targeted_robot_ids"] != before["targeted_robot_ids"]
    ):
        raise RuntimeError(f"Stage 2 state did not survive Controller restart: {after}")
    return {
        "before": before,
        "after": after,
        "container_started_at_before": prior_start,
        "container_started_at_after": restarted_at,
        "stopped_at_utc": stopped_at,
        "ready_after_restart_at_utc": ready_at,
        "stop_to_ready_seconds": downtime,
    }


def launch(
    client: httpx.Client,
    cohort: str,
    baseline: str,
    candidate: str,
    soak: float,
) -> dict[str, Any]:
    response = client.post(
        "/v1/rollouts",
        headers={"Idempotency-Key": f"drill-{cohort}"},
        json={
            "selector": {"cohort": cohort},
            "target_digest": candidate,
            "baseline_digest": baseline,
            "policy": {
                "soak_seconds": soak,
                "stage_timeout_seconds": 105,
                "heartbeat_max_age_seconds": 20,
                "min_samples_per_robot": 2,
            },
        },
    )
    response.raise_for_status()
    result = response.json()
    if not isinstance(result, dict):
        raise TypeError("Controller creation did not return a JSON object")
    return result


def observe(
    args: argparse.Namespace,
    registry: httpx.Client,
    controller: httpx.Client,
    runtime: Runtime,
    robots: list[Robot],
    cohort: str,
    baseline: str,
    candidate: str,
) -> dict[str, Any]:
    start = time.monotonic()
    rollout = launch(controller, cohort, baseline, candidate, args.soak_seconds)
    rollout_path = f"/v1/rollouts/{rollout['id']}"
    started_utc = datetime.now(UTC).isoformat()
    print(f"Rollout {rollout['id']} started", flush=True)
    write_json(
        runtime.directory / "run.json",
        {"rollout_id": rollout["id"], "status": "started"},
    )
    timeline = []
    restart = None
    reached = set()
    targeted = set()
    canary_id = robots[0].robot_id
    first_degraded_observed = None
    previous = None
    while time.monotonic() - start < args.timeout:
        rollout = read_json(controller, rollout_path)
        rows = robot_states(registry, robots, cohort)
        snapshot = safe_trial_snapshot(rollout, rows, candidate)
        if snapshot != previous:
            timeline.append(
                {"elapsed_seconds": round(time.monotonic() - start, 3), **snapshot}
            )
            previous = snapshot
            print(
                f"{snapshot['status']} stage {snapshot['stage_percent']}%  "
                f"{len(snapshot['candidate_reported_robot_ids'])}/20 on candidate",
                flush=True,
            )
        reached.update(snapshot["candidate_reported_robot_ids"])
        targeted.update(snapshot["targeted_robot_ids"])
        canary = rows[canary_id]
        if (
            args.scenario == "rollback"
            and first_degraded_observed is None
            and canary["current_digest"] == candidate
            and canary["health_summary"].get("status") == "degraded"
        ):
            first_degraded_observed = canary
        if (
            args.scenario == "healthy"
            and restart is None
            and snapshot["stage_percent"] == 25
            and snapshot["status"] == "running"
            and len(snapshot["targeted_robot_ids"]) == 5
        ):
            restart = restart_in_stage_two(
                controller, registry, runtime, robots, cohort, candidate, snapshot
            )
            print(
                "Controller restarted during 25%; same rollout and cohort", flush=True
            )
        if rollout["status"] in {"succeeded", "rolled_back", "aborted"}:
            break
        time.sleep(POLL_SECONDS)
    else:
        raise TimeoutError(f"Rollout did not finish: {rollout_path}")
    expected_status = "succeeded" if args.scenario == "healthy" else "rolled_back"
    if rollout["status"] != expected_status:
        raise RuntimeError(f"Expected {expected_status}, got {rollout}")
    expected_digest = candidate if args.scenario == "healthy" else baseline
    if any(
        row["current_digest"] != expected_digest
        or row["target_digest"] != expected_digest
        or row["health_summary"].get("status") != "healthy"
        for row in rows.values()
    ):
        raise RuntimeError("Controller finished but Registry state has not converged")
    if args.scenario == "healthy" and restart is None:
        raise RuntimeError("Healthy run did not verify a restart during 25%")
    events = fetch_audit(controller, rollout["id"])
    history = reconstruct(events, candidate, baseline)
    rollback = None
    if args.scenario == "healthy":
        stages = [event["stage_percent"] for event in history["stages_started"]]
        completed = [event["stage_percent"] for event in history["stages_completed"]]
        by_stage = history["candidate_assignments_by_stage"]
        assigned = [
            robot_id for stage_ids in by_stage.values() for robot_id in stage_ids
        ]
        if (
            stages != [5, 25, 100]
            or completed != stages
            or history["candidate_assignment_counts"] != {"5": 1, "25": 5, "100": 20}
            or {stage: len(ids) for stage, ids in by_stage.items()}
            != {5: 1, 25: 4, 100: 15}
            or len(assigned) != len(set(assigned))
            or history["terminal"]["event"] != "rollout_succeeded"
        ):
            raise RuntimeError("Audit did not prove one assignment per healthy robot")
    else:
        rollback = verify_rollback(events, history, canary_id, candidate, baseline)
        agent_events = runtime.logs(robots[0].service)
        bare_baseline = baseline.removeprefix("sha256:")
        bare_candidate = candidate.removeprefix("sha256:")
        [activation] = [
            index
            for index, event in enumerate(agent_events)
            if event.get("event") == "artifact_activated"
            and event.get("digest") == bare_candidate
        ]
        restore_events = [
            row
            for row in agent_events[activation + 1 :]
            if row.get("digest") == bare_baseline
        ]
        [verified] = [
            row for row in restore_events if row["event"] == "cached_artifact_verified"
        ]
        if any(row["event"] == "bundle_download" for row in restore_events):
            raise RuntimeError("Agent downloaded the baseline during rollback")
        rollback["cached_baseline_verified"] = verified
        rollback["baseline_downloads_after_candidate_activation"] = 0
    elapsed = (
        timestamp(history["terminal"]["occurred_at"])
        - timestamp(history["creation"]["occurred_at"])
    ).total_seconds()
    if args.scenario == "healthy" and not 0 <= elapsed < 600:
        raise RuntimeError(
            f"Healthy rollout took {elapsed}s from creation to completion"
        )
    return {
        "rollout": rollout,
        "audit": events,
        "audit_reconstruction": history,
        "started_utc": started_utc,
        "observed_seconds": round(time.monotonic() - start, 3),
        "created_to_terminal_seconds": elapsed,
        "timeline": timeline,
        "controller_restart": restart,
        "targeted_robot_ids": sorted(targeted),
        "candidate_reported_robot_ids": sorted(reached),
        "first_degraded_observed": first_degraded_observed,
        "final_registry_robot_states": rows,
        "rollback": rollback,
    }


def prepare_run(args: argparse.Namespace) -> None:
    directory = args.run_dir.resolve()
    directory.mkdir(mode=0o700, parents=True)
    trust = args.trust.resolve()
    stack_environment = fresh_stack_environment()
    operator_key = stack_environment["OPERATOR_API_KEY"]
    evaluator_key = stack_environment["EVALUATOR_API_KEY"]
    runtime = Runtime(
        args.project,
        directory,
        trust,
        args.registry_port,
        False,
        {**stack_environment, "CONTROLLER_PORT": str(args.controller_port)},
    )
    revision = (
        os.environ.get("W06_BUILD_SHA")
        or subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=30
        ).strip()
    )
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("W06_BUILD_SHA must be a full Git commit SHA")
    runtime.env["W06_BUILD_SHA"] = revision
    runtime.image = f"{args.project}-agent:{revision}"
    images = {
        **{
            role: f"ingen-w06-{role}:{revision}"
            for role in ("controller", "registry", "minio")
        },
        "agent": runtime.image,
    }
    runtime.command.extend(["-f", "infra/local/rollout.compose.yaml"])
    runtime.require_new_project()
    cohort = "w06-" + secrets.token_hex(5)
    try:
        runtime.start_registry()
        runtime.call("up", "-d", "--build", "controller")
        with (
            httpx.Client(
                base_url=f"http://127.0.0.1:{args.registry_port}",
                headers={"Authorization": f"Bearer {operator_key}"},
                timeout=90,
            ) as registry,
            httpx.Client(
                base_url=f"http://127.0.0.1:{args.controller_port}",
                headers={"Authorization": f"Bearer {operator_key}"},
                timeout=20,
            ) as controller,
            ThreadPoolExecutor(max_workers=8) as pool,
        ):
            wait_for_controller(controller)
            artifacts = {}
            decisions = {}
            for name in ("baseline", "candidate"):
                artifact, decision = publish(
                    registry,
                    args.fixtures / f"{name}.tar",
                    args.fixtures / name,
                    evaluator_key,
                )
                artifacts[name] = artifact
                decisions[name] = decision
            baseline = "sha256:" + artifacts["baseline"]["digest"]
            candidate = "sha256:" + artifacts["candidate"]["digest"]
            if baseline == candidate:
                raise ValueError("The drill requires two approved digests")
            robots = enroll(registry, directory, cohort, 20)
            faults = Faults(args.loss_percent, 0, 0, 0)
            degraded = robots[0].service if args.scenario == "rollback" else None
            runtime.configure(robots, faults, degraded, candidate)
            runtime.start_agents(robots)
            initial_netem = {}
            if faults.loss_percent:
                registry_ip = runtime.registry_ip()
                list(
                    pool.map(
                        lambda robot: runtime.configure_network(robot, registry_ip),
                        robots,
                    )
                )
                netem = pool.map(
                    lambda robot: runtime.netem(robot, faults.loss_percent, 0), robots
                )
                initial_netem = dict(
                    zip((robot.service for robot in robots), netem, strict=True)
                )
            runtime.allow_agents(robots)
            wait_for_heartbeats(registry, robots, cohort)
            warmed = {"target_digest": baseline, "cohort": cohort, "timeline": []}
            warm_started = time.monotonic()
            list(pool.map(lambda robot: assign(registry, robot, baseline), robots))
            warmed["robots"] = wait_for_target(
                registry,
                robots,
                warmed,
                directory / "warmup.json",
                warm_started,
                args.timeout,
                None,
            )
            print("All 20 baseline agents healthy; ready to start rollout", flush=True)
            write_json(directory / "run.json", {"status": "ready"})
            time.sleep(args.start_delay_seconds)
            result = observe(
                args, registry, controller, runtime, robots, cohort, baseline, candidate
            )
            final_netem = (
                dict(
                    zip(
                        (robot.service for robot in robots),
                        pool.map(runtime.read_netem, robots),
                        strict=True,
                    )
                )
                if faults.loss_percent
                else {}
            )
            image_ids = subprocess.check_output(
                ["docker", "image", "inspect", "--format", "{{.Id}}", *images.values()],
                cwd=ROOT,
                env=runtime.env,
                text=True,
                timeout=30,
            ).splitlines()
            evidence = {
                "scenario": args.scenario,
                "cohort": cohort,
                "build": {
                    "source_revision": revision,
                    **{f"{role}_image": tag for role, tag in images.items()},
                    "image_ids": dict(zip(images, image_ids, strict=True)),
                },
                "fixture_setup": {"artifacts": artifacts, "gate_decisions": decisions},
                "baseline_warmup": warmed,
                "fault_injection": {
                    "loss_percent": faults.loss_percent,
                    "direction": "agent egress to Registry",
                    "initial_qdisc": initial_netem,
                    "final_qdisc": final_netem,
                    "degraded_candidate_agent": degraded,
                },
                **result,
            }
            write_json(args.report, evidence)
            write_json(
                directory / "run.json",
                {"rollout_id": result["rollout"]["id"], "status": "finished"},
            )
            print(f"Verified evidence written to {args.report}", flush=True)
    except httpx.HTTPStatusError as error:
        raise RuntimeError(
            f"Drill API error {error.response.status_code}: {error.response.text}"
        ) from error
    finally:
        if not args.keep:
            runtime.call("down", "--volumes")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("healthy", "rollback"), required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--trust", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--registry-port", type=int, default=8025)
    parser.add_argument("--controller-port", type=int, default=8027)
    parser.add_argument("--loss-percent", type=float, default=10)
    parser.add_argument("--start-delay-seconds", type=float, default=0)
    parser.add_argument("--soak-seconds", type=float, default=8)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.loss_percent <= 100 or min(args.timeout, args.soak_seconds) <= 0:
        parser.error("Use positive time limits and a loss percentage between 0 and 100")
    if args.start_delay_seconds < 0:
        parser.error("The recording pre-roll must be nonnegative")
    prepare_run(args)


if __name__ == "__main__":
    main()
