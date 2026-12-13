"""Publish, evaluate and roll out signed artifacts on a disposable local fleet."""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--trust", type=Path, required=True)
    parser.add_argument("--golden", type=Path, default=None)
    parser.add_argument("--scenario", choices=["healthy", "rollback"], required=True)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--project", default=None)
    parser.add_argument("--registry-port", type=int, default=8055)
    parser.add_argument("--controller-port", type=int, default=8056)
    parser.add_argument("--grafana-port", type=int, default=3015)
    parser.add_argument("--prometheus-port", type=int, default=9105)
    parser.add_argument("--start-delay", type=float, default=25)
    parser.add_argument("--linger", type=float, default=45)
    args = parser.parse_args()
    args.project = args.project or f"ingen-w08-{args.scenario}-{secrets.token_hex(3)}"
    if (
        not args.project.startswith("ingen-w08-")
        or min(args.start_delay, args.linger) < 0
    ):
        parser.error("use a fresh ingen-w08- project and nonnegative time allowances")

    repo, fixtures, trust, run, evidence = (
        path.resolve()
        for path in (args.repo, args.fixtures, args.trust, args.run_dir, args.evidence)
    )
    golden = args.golden.resolve() if args.golden else repo / "eval/golden"
    if not (golden / "images").is_dir():
        parser.error("prepare the frozen evaluation data or specify --golden")
    if "W06_BUILD_SHA" in os.environ:
        parser.error("unset W06_BUILD_SHA to record the current Git commit")
    if run.exists() or evidence.exists():
        parser.error("choose fresh run and evidence directories")
    evidence.mkdir(mode=0o700, parents=True)
    report = evidence / f"{args.scenario}.json"
    sys.path.insert(0, str(repo))
    from agent.artifacts import sha256
    from agent.evaluation import Evaluation
    from sim import rollout_drill
    from sim.runtime import Runtime

    def record(event, **fields):
        row = {"time_utc": datetime.now(UTC).isoformat(), "event": event, **fields}
        with (evidence / "flow.jsonl").open("a") as stream:
            stream.write(json.dumps(row) + "\n")
        print(json.dumps(row), flush=True)

    class ObservableRuntime(Runtime):
        def __init__(self, project, directory, trust_dir, port, _observability, stack):
            super().__init__(project, directory, trust_dir, port, True, stack)
            token = directory / "prometheus-registry.token"
            token.write_text(secrets.token_urlsafe(32) + "\n")
            token.chmod(0o444)
            self.env["W05_GRAFANA_PORT"] = str(args.grafana_port)
            self.env["W05_PROMETHEUS_PORT"] = str(args.prometheus_port)
            # Return large, temporary model buffers to Linux between requests.
            self.heap = {
                "MALLOC_ARENA_MAX": "2",
                "MALLOC_TRIM_THRESHOLD_": "131072",
                "MALLOC_MMAP_THRESHOLD_": "131072",
            }
            tuning = directory / "local-memory.json"
            services = {
                name: {"environment": self.heap} for name in ("registry", "controller")
            }
            tuning.write_text(json.dumps({"services": services}))
            self.command.extend(["-f", str(tuning)])

        def configure(self, robots, faults, degraded_robot, digest):
            super().configure(robots, faults, degraded_robot, digest)
            overlay = json.loads(self.overlay.read_text())
            for service in overlay["services"].values():
                service["environment"].update(self.heap)
            self.overlay.write_text(json.dumps(overlay))

        def call(self, *command, capture=False):
            if command and command[0] == "down" and report.is_file():
                record("dashboard_review_window", seconds=args.linger)
                time.sleep(args.linger)
            return super().call(*command, capture=capture)

    original_launch = rollout_drill.launch

    def trace_publish(client, bundle, evaluation, evaluator_key):
        # Fresh inference after admission, with a separate process per bundle.
        response = client.post(
            "/v1/artifacts",
            content=bundle.read_bytes(),
            headers={"Content-Type": "application/x-tar"},
        )
        response.raise_for_status()
        digest = response.json()["digest"]
        fields = {"artifact": bundle.stem, "digest": digest}
        record(
            "signed_artifact_published",
            **fields,
            status=response.status_code,
            state=response.json()["state"],
        )
        evaluation = run / "evaluations" / bundle.stem
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pipeline.evaluate",
                str(bundle),
                "--trust",
                str(trust),
                "--golden",
                str(golden),
                "--out",
                str(evaluation),
            ],
            check=True,
        )
        result = Evaluation.model_validate_json(
            (evaluation / "evidence.json").read_bytes()
        )
        if result.artifact_digest != digest or result.report_sha256 != sha256(
            (evaluation / "report.json").read_bytes()
        ):
            raise ValueError(
                "Evaluation does not match the published artifact or report"
            )
        record(
            "inference_completed",
            **fields,
            **result.overall.model_dump(),
            slices=len(result.slices),
            report_sha256=result.report_sha256,
        )
        for name in ("report.json", "evidence.json"):
            (evidence / f"{bundle.stem}-{name}").write_bytes(
                (evaluation / name).read_bytes()
            )
        response = client.post(
            f"/v1/artifacts/{digest}/evaluations",
            json=result.model_dump(mode="json"),
            headers={"Authorization": f"Bearer {evaluator_key}"},
        )
        response.raise_for_status()
        decision = response.json()
        record(
            "evaluation_gate",
            **fields,
            status=response.status_code,
            passed=decision["passed"],
            gate_evidence_id=decision["id"],
        )
        if not decision["passed"]:
            raise RuntimeError(
                f"Evaluation gate blocked approval: {decision['violations']}"
            )
        response = client.patch(
            f"/v1/artifacts/{digest}/lifecycle",
            json={
                "expected_state": "evaluated",
                "state": "approved",
                "reason": "Isolated local capstone simulation",
            },
        )
        response.raise_for_status()
        approved = response.json()
        record(
            "operator_approved",
            **fields,
            status=response.status_code,
            state=approved["state"],
        )
        return approved, decision

    def trace_launch(client, cohort, baseline, candidate, soak):
        result = original_launch(client, cohort, baseline, candidate, soak)
        record(
            "staged_rollout_created",
            rollout_id=result["id"],
            requested_stages=[5, 25, 100],
            baseline=baseline,
            candidate=candidate,
        )
        return result

    rollout_drill.Runtime = ObservableRuntime
    rollout_drill.publish = trace_publish
    rollout_drill.launch = trace_launch
    os.chdir(repo)
    rollout_drill.prepare_run(
        argparse.Namespace(
            scenario=args.scenario,
            fixtures=fixtures,
            trust=trust,
            run_dir=run,
            project=args.project,
            registry_port=args.registry_port,
            controller_port=args.controller_port,
            loss_percent=10,
            start_delay_seconds=args.start_delay,
            soak_seconds=8,
            timeout=300,
            report=report,
            keep=False,
        )
    )


if __name__ == "__main__":
    main()
