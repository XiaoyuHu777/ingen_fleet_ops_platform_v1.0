"""Measure five reliability drills against a disposable local fleet."""

import argparse
import json
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

import httpx

from agent.artifacts import (
    Manifest,
    archive,
    canonical_json,
    read_archive,
    read_manifest,
    sha256,
)
from agent.evaluation import Evaluation
from agent.verify import BUNDLE_MEMBERS, load_trust, verify_bundle
from pipeline.evaluate import host_profile
from pipeline.sign import generate_key, sign_package
from sim.fleet import assign, enroll, publish, wait_for_heartbeats, wait_for_target
from sim.rollout_audit import fetch_audit, read_json, reconstruct, timestamp
from sim.rollout_drill import (
    launch,
    robot_states,
    safe_trial_snapshot,
    wait_for_controller,
)
from sim.runtime import (
    ROOT,
    Faults,
    Robot,
    Runtime,
    fresh_stack_environment,
    write_json,
)

Observation = TypeVar("Observation")


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def until(
    label: str, check: Callable[[], Observation | None], timeout: float = 60
) -> Observation:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = check()
        except httpx.TransportError:
            result = None
        if result is not None:
            return result
        time.sleep(0.4)
    raise TimeoutError(f"No evidence of {label} within {timeout:g} s")


def probe(client: httpx.Client, path: str = "/readyz") -> dict[str, Any]:
    response = client.get(path, timeout=6)
    return {"http_status": response.status_code, **response.json()}


def ready(client: httpx.Client) -> None:
    until(
        "dependency readiness",
        lambda: True if probe(client)["http_status"] == 200 else None,
    )


def upload(registry: httpx.Client, bundle: bytes) -> dict[str, Any]:
    response = registry.post(
        "/v1/artifacts", content=bundle, headers={"Content-Type": "application/x-tar"}
    )
    result = response.json()
    return {
        "http_status": response.status_code,
        "code": result.get("error", {}).get("code"),
        "request_id": response.headers.get("X-Request-ID"),
    }


def rejected(registry: httpx.Client, bundle: bytes, code: str) -> dict[str, Any]:
    started = time.monotonic()
    outcome = upload(registry, bundle)
    if (outcome["http_status"], outcome["code"]) != (422, code):
        raise RuntimeError(f"Expected a 422 {code} response, got {outcome}")
    return {**outcome, "request_seconds": round(time.monotonic() - started, 3)}


def corrupted_upload(registry: httpx.Client, bundle: bytes) -> dict[str, Any]:
    members = read_archive(bundle, BUNDLE_MEMBERS)
    digest = sha256(members["manifest.json"])
    manifest = read_manifest(members["manifest.json"])

    def matching_artifacts() -> list[dict[str, Any]]:
        return read_json(
            registry,
            "/v1/artifacts",
            params={"name": manifest.name, "version": manifest.version},
        )["items"]

    if matching_artifacts():
        raise RuntimeError("Corruption drill requires a previously unpublished fixture")
    payload = bytearray(members["payload.tar"])
    payload[len(payload) // 2] ^= 1
    damaged = archive({**members, "payload.tar": bytes(payload)})
    failure = rejected(registry, damaged, "payload_hash_mismatch")
    unsigned = rejected(
        registry,
        archive(
            {name: data for name, data in members.items() if name != "signature.json"}
        ),
        "unsigned",
    )
    after_rejection = matching_artifacts()
    if after_rejection:
        raise RuntimeError("Rejected input unexpectedly created a Registry record")
    started = time.monotonic()
    valid = upload(registry, bundle)
    matching = matching_artifacts()
    if valid["http_status"] != 201 or [
        (row["digest"], row["state"]) for row in matching
    ] != [(digest, "published")]:
        raise RuntimeError("Verified replacement could not be published")
    return {
        "observed_at_utc": utc_now(),
        "digest": digest,
        "corrupted": failure,
        "unsigned": unsigned,
        "matching_registry_records_after_rejection": len(after_rejection),
        "valid_reupload": valid,
        "valid_reupload_seconds": round(time.monotonic() - started, 3),
    }


def agent_event(
    runtime: Runtime, robot: Robot, **expected: object
) -> dict[str, Any] | None:
    for row in reversed(runtime.logs(robot.service)):
        if all(row.get(key) == value for key, value in expected.items()):
            return {
                key: row[key]
                for key in (
                    "event",
                    "digest",
                    "status",
                    "request-id",
                    "duration_ms",
                    "range_offset",
                    "resumed_bytes",
                    "bytes",
                    "error",
                )
                if key in row
            }
    return None


def object_store_outage(
    registry: httpx.Client,
    runtime: Runtime,
    robot: Robot,
    cohort: str,
    baseline: str,
    candidate: str,
    bundle_bytes: int,
) -> dict[str, Any]:
    digest = candidate.removeprefix("sha256:")
    baseline_slot = runtime.partial(robot, digest)["active"]
    assign(registry, robot, candidate)

    def transferring() -> dict[str, Any] | None:
        row = runtime.partial(robot, digest)
        return (
            row
            if 0 < row["part_bytes"] < bundle_bytes and row["active"] == baseline_slot
            else None
        )

    before = until("an incomplete on-disk candidate transfer", transferring)
    injected = utc_now()
    started = time.monotonic()
    runtime.call("stop", "--timeout", "1", "minio")
    try:
        outage = probe(registry)
        if (
            outage["http_status"] != 503
            or outage["dependencies"].get("object_store") == "ok"
        ):
            raise RuntimeError(f"Readiness did not detect MinIO loss: {outage}")
        # The Registry buffers each requested range. Stop the transfer and use
        # the persisted offset to make a fresh storage read during the outage.
        runtime.call("kill", "--signal", "SIGKILL", robot.service)
        runtime.restart_after_crash(robot, Faults(0, 0, 0, 0), None)
        denied = until(
            "an agent range read rejected during storage outage",
            lambda: agent_event(
                runtime, robot, event="bundle_download", digest=digest, status=503
            ),
        )
        current = robot_states(registry, [robot], cohort)[robot.robot_id]
        staged = runtime.partial(robot, digest)
        if (
            denied["range_offset"] < before["part_bytes"]
            or not before["part_bytes"] <= staged["part_bytes"] < bundle_bytes
            or current["current_digest"] != baseline
            or staged["active"] != baseline_slot
        ):
            raise RuntimeError("The staged transfer or active baseline did not survive")
        detection_seconds = round(time.monotonic() - started, 3)
    finally:
        runtime.call("start", "minio")
    restored = time.monotonic()
    ready(registry)
    resumed = until(
        "candidate transfer resumed with validated partial bytes",
        lambda: agent_event(runtime, robot, event="download_complete", digest=digest),
        120,
    )
    if resumed["resumed_bytes"] != staged["part_bytes"]:
        raise RuntimeError(
            "Agent restarted the download instead of retaining its range"
        )
    settled = {"target_digest": candidate, "cohort": cohort, "timeline": []}
    wait_for_target(
        registry,
        [robot],
        settled,
        runtime.directory / "download-recovery.json",
        restored,
        90,
        None,
    )
    return {
        "injected_at_utc": injected,
        "bundle_bytes": bundle_bytes,
        "before_outage_partial_bytes": before["part_bytes"],
        "staged_bytes_when_unavailable": staged["part_bytes"],
        "registry_ready_during_outage": outage,
        "failed_range": denied,
        "baseline_retained": True,
        "recovery_range": resumed,
        "verified_activation": agent_event(
            runtime, robot, event="artifact_activated", digest=digest
        ),
        "injection_to_failed_range_seconds": detection_seconds,
        "restart_to_healthy_candidate_seconds": settled["convergence_seconds"],
    }


def database_outage(
    registry: httpx.Client,
    controller: httpx.Client,
    runtime: Runtime,
) -> dict[str, Any]:
    injected = utc_now()
    started = time.monotonic()
    runtime.call("stop", "--timeout", "1", "postgres")
    try:
        observed = {"registry": probe(registry), "controller": probe(controller)}
        liveness = probe(registry, "/healthz")["http_status"]
        if (
            observed["registry"]["http_status"] != 503
            or observed["registry"]["dependencies"].get("database") == "ok"
            or observed["controller"]["http_status"] != 503
            or liveness != 200
        ):
            raise RuntimeError(f"Outage was not reflected in readiness: {observed}")
        detection_seconds = round(time.monotonic() - started, 3)
    finally:
        runtime.call("start", "postgres")
    recovering = time.monotonic()
    ready(registry)
    wait_for_controller(controller)
    return {
        "injected_at_utc": injected,
        "ready_during_outage": observed,
        "registry_liveness_http_status": liveness,
        "injection_to_detection_seconds": detection_seconds,
        "restart_to_ready_seconds": round(time.monotonic() - recovering, 3),
        "ready_after_recovery": {
            "registry": probe(registry),
            "controller": probe(controller),
        },
    }


def controller_crash(controller: httpx.Client, runtime: Runtime) -> dict[str, Any]:
    container = runtime.call("ps", "-q", "controller", capture=True).strip()

    def container_state() -> dict[str, Any]:
        state = json.loads(
            subprocess.check_output(
                ["docker", "inspect", "--format", "{{json .State}}", container],
                env=runtime.env,
                cwd=ROOT,
                timeout=20,
                text=True,
            )
        )
        return {
            key: state[key]
            for key in ("StartedAt", "FinishedAt", "Running", "ExitCode")
        }

    before = container_state()
    injected = utc_now()
    started = time.monotonic()
    runtime.call("kill", "--signal", "SIGKILL", "controller")
    killed = container_state()
    if killed["Running"] or killed["ExitCode"] != 137:
        raise RuntimeError(f"Controller did not crash with SIGKILL: {killed}")
    try:
        probe(controller)
    except httpx.TransportError as error:
        detected = type(error).__name__
    else:
        raise RuntimeError("Controller accepted a request after abrupt process exit")
    down_seconds = round(time.monotonic() - started, 3)
    restart = time.monotonic()
    runtime.call("start", "controller")
    wait_for_controller(controller)
    after = container_state()
    if not after["Running"] or after["StartedAt"] == before["StartedAt"]:
        raise RuntimeError("Controller process was not restarted")
    return {
        "injected_at_utc": injected,
        "detection": detected,
        "container_before": before,
        "container_exited": killed,
        "container_restarted": after,
        "injection_to_detection_seconds": down_seconds,
        "restart_to_ready_seconds": round(time.monotonic() - restart, 3),
    }


def rollout_failures(
    registry: httpx.Client,
    controller: httpx.Client,
    runtime: Runtime,
    robots: list[Robot],
    cohort: str,
    baseline: str,
    candidate: str,
    report: dict[str, Any],
    report_path: Path,
) -> None:
    rollout = launch(controller, cohort, baseline, candidate, 20)
    rollout_path = f"/v1/rollouts/{rollout['id']}"

    def snapshot() -> dict[str, Any]:
        return safe_trial_snapshot(
            read_json(controller, rollout_path),
            robot_states(registry, robots, cohort),
            candidate,
        )

    def run_stage(
        step: int, count: int, inject: Callable[[], dict[str, Any]], key: str
    ) -> None:
        def at_stage() -> dict[str, Any] | None:
            seen = snapshot()
            if seen["status"] in {"succeeded", "rolled_back", "aborted"}:
                raise RuntimeError(
                    f"Rollout ended before {step}% fault injection: {seen}"
                )
            return (
                seen
                if seen["stage_percent"] == step
                and len(seen["targeted_robot_ids"]) == count
                else None
            )

        before = until(f"{step}% stage with {count} durable assignments", at_stage, 110)
        result = inject()
        after = snapshot()
        if (
            after["status"] != "running"
            or after["stage_percent"] != step
            or before["targeted_robot_ids"] != after["targeted_robot_ids"]
        ):
            raise RuntimeError(
                f"Expected preserved {step}% stage and assignments: {after}"
            )
        report[key] = {**result, "before": before, "after": after}
        write_json(report_path, report)
        print(f"PASS {key} at {step}%", flush=True)

    run_stage(
        5, 1, lambda: database_outage(registry, controller, runtime), "database_outage"
    )
    run_stage(25, 5, lambda: controller_crash(controller, runtime), "controller_crash")

    def terminal() -> dict[str, Any] | None:
        seen = snapshot()
        return (
            seen if seen["status"] in {"succeeded", "rolled_back", "aborted"} else None
        )

    final = until("rollout reaches a terminal phase", terminal, 200)
    history = reconstruct(fetch_audit(controller, rollout["id"]), candidate, baseline)
    elapsed = (
        timestamp(history["terminal"]["occurred_at"])
        - timestamp(history["creation"]["occurred_at"])
    ).total_seconds()
    assignments = [
        robot_id
        for group in history["candidate_assignments_by_stage"].values()
        for robot_id in group
    ]
    if (
        final["status"] != "succeeded"
        or len(final["candidate_reported_robot_ids"]) != len(robots)
        or history["candidate_assignment_counts"] != {"5": 1, "25": 5, "100": 20}
        or len(assignments) != len(robots)
        or len(set(assignments)) != len(robots)
        or not 0 < elapsed < 600
    ):
        raise RuntimeError(
            f"Rollout safety requirements failed after recovery: {final}"
        )
    report["rollout_remeasurement"] = {
        "rolled_out_in_seconds": elapsed,
        "assignments_by_stage": history["candidate_assignment_counts"],
        "duplicate_assignments": len(assignments) - len(set(assignments)),
        "final": final,
    }
    write_json(report_path, report)


def new_signed_fixture(
    directory: Path, original: bytes, trust: Path
) -> tuple[Path, Path, str]:
    verified = verify_bundle(original, load_trust(trust))
    original_members = read_archive(original, BUNDLE_MEMBERS)
    version = verified.manifest.version.split("+", 1)[0].split("-", 1)[0].split(".")
    version[2] = str(int(version[2]) + 100)
    metadata = {**verified.manifest.model_dump(), "version": ".".join(version)}
    package = directory / "rotation-package"
    package.mkdir()
    (package / "manifest.json").write_bytes(
        canonical_json(Manifest.model_validate(metadata))
    )
    (package / "payload.tar").write_bytes(original_members["payload.tar"])
    keys = directory / "rotation-key"
    generate_key(keys)
    [public_key] = (keys / "public").glob("*.pem")
    bundle = directory / "rotated.tar"
    digest = sign_package(package, keys / "signing.pem", bundle)
    return bundle, public_key, "sha256:" + digest


def comparable_evaluations(
    fixtures: Path,
    directory: Path,
    trust: Path,
    rotated: Path,
    new_key: Path,
) -> dict[str, Path]:
    rotation_trust = directory / "evaluation-trust"
    rotation_trust.mkdir()
    shutil.copyfile(new_key, rotation_trust / new_key.name)
    profile = host_profile()
    evaluations = {}
    for role, bundle, keys in (
        ("baseline", fixtures / "baseline.tar", trust),
        ("candidate", fixtures / "candidate.tar", trust),
        ("rotation", rotated, rotation_trust),
    ):
        prior = fixtures / role
        evidence = prior / "evidence.json"
        if (
            role != "rotation"
            and evidence.is_file()
            and Evaluation.model_validate_json(evidence.read_bytes()).benchmark_profile
            == profile
        ):
            evaluations[role] = prior
            continue
        evaluation = directory / f"{role}-evaluation"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pipeline.evaluate",
                str(bundle),
                "--trust",
                str(keys),
                "--out",
                str(evaluation),
            ],
            check=True,
            cwd=ROOT,
            timeout=600,
        )
        evaluations[role] = evaluation
    return evaluations


def signing_rotation(
    registry: httpx.Client,
    runtime: Runtime,
    robot: Robot,
    cohort: str,
    old: bytes,
    old_digest: str,
    old_key_id: str,
    new: Path,
    public_key: Path,
    new_digest: str,
    evaluation: Path,
    evaluator_key: str,
) -> dict[str, Any]:
    started = time.monotonic()
    observed = utc_now()
    before = rejected(registry, new.read_bytes(), "wrong_key")
    shutil.copyfile(public_key, runtime.trust / public_key.name)
    overlap = upload(registry, old)
    if overlap["http_status"] != 200:
        raise RuntimeError("Old signature failed during the trust overlap")
    approved, gate = publish(registry, new, evaluation, evaluator_key)
    if approved["signing_key_id"] != public_key.stem or not gate["passed"]:
        raise RuntimeError("The signed replacement failed promotion")
    assign(registry, robot, new_digest)
    assigned = time.monotonic()

    def rotated() -> dict[str, Any] | None:
        current = robot_states(registry, [robot], cohort)[robot.robot_id]
        if (
            current["current_digest"] == new_digest
            and current["health_summary"].get("status") == "healthy"
        ):
            return current
        return None

    until("a healthy heartbeat on the newly signed artifact", rotated, 90)
    activation = round(time.monotonic() - assigned, 3)
    retired = utc_now()
    (runtime.trust / f"{old_key_id}.pem").unlink()
    after = rejected(registry, old, "wrong_key")
    assign(registry, robot, old_digest)
    refused = until(
        "agent rejects an approved artifact signed by the retired key",
        lambda: agent_event(
            runtime,
            robot,
            event="verification_failed",
            digest=old_digest.removeprefix("sha256:"),
            error="wrong_key",
        ),
    )
    state = robot_states(registry, [robot], cohort)[robot.robot_id]
    if state["current_digest"] != new_digest:
        raise RuntimeError("Retired key was accepted for agent activation")
    assign(registry, robot, new_digest)
    return {
        "started_at_utc": observed,
        "retired_at_utc": retired,
        "old_key_id": old_key_id,
        "new_key_id": public_key.stem,
        "new_digest": new_digest,
        "new_key_before_trust": before,
        "old_key_during_overlap": overlap,
        "old_key_after_retirement": after,
        "agent_rejects_retired_key": refused,
        "pilot_kept_rotated_artifact": True,
        "pilot_activation_seconds": activation,
        "full_probe_seconds": round(time.monotonic() - started, 3),
    }


def run(args: argparse.Namespace) -> None:
    directory = args.run_dir.resolve()
    directory.mkdir(mode=0o700, parents=True)
    baseline_bundle = (args.fixtures / "baseline.tar").read_bytes()
    candidate_bundle = (args.fixtures / "candidate.tar").read_bytes()
    trusted = load_trust(args.trust)
    old_id = verify_bundle(candidate_bundle, trusted).key_id
    trust = directory / "public-trust"
    trust.mkdir()
    for path in args.trust.glob("*.pem"):
        shutil.copyfile(path, trust / path.name)
    if not (trust / f"{old_id}.pem").is_file():
        raise ValueError("The fixture signing key must be stored under its key ID")
    if verify_bundle(baseline_bundle, trusted).key_id != old_id:
        raise ValueError("Both reference fixtures must share the old signing key")
    new, new_pub, new_digest = new_signed_fixture(directory, candidate_bundle, trust)
    evaluations = comparable_evaluations(args.fixtures, directory, trust, new, new_pub)

    env = fresh_stack_environment()
    runtime = Runtime(
        args.project,
        directory,
        trust,
        args.registry_port,
        False,
        {**env, "CONTROLLER_PORT": str(args.controller_port)},
    )
    runtime.env["W06_BUILD_SHA"] = runtime.project
    runtime.command.extend(["-f", "infra/local/rollout.compose.yaml"])
    runtime.require_new_project()
    full = args.scenario == "full"
    report: dict[str, Any] = {
        "started_at_utc": utc_now(),
        "source_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "source_has_uncommitted_changes": bool(
            subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip()
        ),
        "fleet_size": 20 if full else 1,
        "configured_packet_loss_percent": 0,
        "result": "running",
    }
    write_json(args.report, report)
    cohort = "w07-" + secrets.token_hex(5)
    try:
        runtime.start_registry()
        if full:
            runtime.call("up", "-d", "--build", "controller")
        with (
            httpx.Client(
                base_url=f"http://127.0.0.1:{args.registry_port}",
                headers={"Authorization": f"Bearer {env['OPERATOR_API_KEY']}"},
                timeout=90,
            ) as registry,
            httpx.Client(
                base_url=f"http://127.0.0.1:{args.controller_port}",
                headers={"Authorization": f"Bearer {env['OPERATOR_API_KEY']}"},
                timeout=20,
            ) as controller,
        ):
            if full:
                wait_for_controller(controller)
                report["corrupted_upload"] = corrupted_upload(
                    registry, candidate_bundle
                )
                write_json(args.report, report)
                print("PASS corrupted_upload and unsigned bundle rejection", flush=True)
            artifacts = {
                name: publish(
                    registry,
                    args.fixtures / f"{name}.tar",
                    evaluations[name],
                    env["EVALUATOR_API_KEY"],
                )[0]
                for name in ("baseline", "candidate")
            }
            baseline = "sha256:" + artifacts["baseline"]["digest"]
            candidate = "sha256:" + artifacts["candidate"]["digest"]
            robots = enroll(registry, directory, cohort, report["fleet_size"])
            runtime.configure(robots, Faults(0, 0, 0, 0), None, candidate)
            if full:
                overlay = json.loads(runtime.overlay.read_text())
                overlay["services"][robots[0].service]["environment"][
                    "INGEN_AGENT_WRITE_DELAY_MS"
                ] = "10"
                write_json(runtime.overlay, overlay)
            runtime.start_agents(robots)
            runtime.allow_agents(robots)
            wait_for_heartbeats(registry, robots, cohort)
            # The canary is slow only to allow observing its durable partial file.
            # Warm the fleet in small batches to bound simultaneous ONNX loads.
            warm_digest = baseline if full else candidate
            for first in range(0, len(robots), 4):
                batch = robots[first : first + 4]
                for robot in batch:
                    assign(registry, robot, warm_digest)
                warmed = {
                    "target_digest": warm_digest,
                    "cohort": cohort,
                    "timeline": [],
                }
                wait_for_target(
                    registry,
                    batch,
                    warmed,
                    directory / "warmup.json",
                    time.monotonic(),
                    100,
                    None,
                )
            if full:
                report["object_store_outage"] = object_store_outage(
                    registry,
                    runtime,
                    robots[0],
                    cohort,
                    baseline,
                    candidate,
                    len(candidate_bundle),
                )
                write_json(args.report, report)
                print("PASS object_store_outage with verified Range resume", flush=True)
                assign(registry, robots[0], baseline)
                warmed = {"target_digest": baseline, "cohort": cohort, "timeline": []}
                wait_for_target(
                    registry,
                    [robots[0]],
                    warmed,
                    directory / "canary-baseline.json",
                    time.monotonic(),
                    75,
                    None,
                )
                rollout_failures(
                    registry,
                    controller,
                    runtime,
                    robots,
                    cohort,
                    baseline,
                    candidate,
                    report,
                    args.report,
                )
                # Rotation continues on one healthy pilot. Release the idle
                # model replicas before uploading the new signed package.
                runtime.call(
                    "stop", "--timeout", "1", *(robot.service for robot in robots[1:])
                )
            report["signing_key_rotation"] = signing_rotation(
                registry,
                runtime,
                robots[0],
                cohort,
                candidate_bundle,
                candidate,
                old_id,
                new,
                new_pub,
                new_digest,
                evaluations["rotation"],
                env["EVALUATOR_API_KEY"],
            )
            print("PASS signing_key_rotation", flush=True)
        report["result"] = "pass"
    except Exception as error:
        report["result"] = "failed"
        report["failure_type"] = type(error).__name__
        raise
    finally:
        report["finished_at_utc"] = utc_now()
        write_json(args.report, report)
        if not args.keep:
            runtime.call("down", "--volumes")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--trust", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--registry-port", type=int, default=8045)
    parser.add_argument("--controller-port", type=int, default=8046)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--scenario", choices=("full", "rotation"), default="full")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    if not args.project.startswith("ingen-w07-"):
        parser.error("Choose a new dedicated Compose project starting with ingen-w07-")
    run(args)


if __name__ == "__main__":
    main()
