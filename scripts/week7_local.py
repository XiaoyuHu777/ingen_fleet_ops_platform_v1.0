"""Run and verify the local Compose environment managed by Terraform."""

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PORTS = {
    "registry": 8035,
    "controller": 8036,
    "prometheus": 9095,
    "grafana": 3005,
}
CHECKS = {
    "registry /healthz": ("registry", "/healthz"),
    "registry /readyz": ("registry", "/readyz"),
    "controller /readyz": ("controller", "/readyz"),
    "operator dashboard": ("controller", "/dashboard"),
    "prometheus /-/ready": ("prometheus", "/-/ready"),
    "grafana /api/health": ("grafana", "/api/health"),
}
OPERATOR_CHECKS = {
    "registry fleet listing": ("registry", "/v1/robots"),
    "controller rollout listing": ("controller", "/v1/rollouts"),
}
COMPOSE_FILES = (
    "infra/local/compose.yaml",
    "infra/local/rollout.compose.yaml",
    "observability/compose.yaml",
    "infra/local/terraform.compose.yaml",
)


def write_once(path: Path, data: str, mode: int) -> None:
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    except FileExistsError:
        return
    with os.fdopen(descriptor, "w") as stream:
        stream.write(data)


def prepare(run: Path) -> None:
    run.mkdir(parents=True, exist_ok=True, mode=0o700)
    trust = run / "public"
    trust.mkdir(exist_ok=True, mode=0o755)
    local_values = {
        "POSTGRES_DB": "fleet_ops",
        "POSTGRES_USER": "fleet_dev",
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
        "MINIO_ROOT_USER": "fleet_service",
        "MINIO_ROOT_PASSWORD": secrets.token_urlsafe(32),
        "OPERATOR_API_KEY": secrets.token_urlsafe(32),
        "EVALUATOR_API_KEY": secrets.token_urlsafe(32),
        "ARTIFACT_BUCKET": "fleet-artifacts",
    }
    write_once(
        run / "compose.env",
        "".join(f"{k}={v}\n" for k, v in local_values.items()),
        0o600,
    )
    # The parent directory is private. Processes with different container UIDs
    # need read access to this single, dedicated observability token.
    write_once(run / "prometheus-registry.token", secrets.token_urlsafe(32), 0o644)


def verify(ports: dict[str, int], run: Path) -> None:
    deadline = time.monotonic() + 90
    local_settings = dict(
        line.split("=", 1) for line in (run / "compose.env").read_text().splitlines()
    )
    for label, (service, route) in {**CHECKS, **OPERATOR_CHECKS}.items():
        request = Request(f"http://127.0.0.1:{ports[service]}{route}")
        if label in OPERATOR_CHECKS:
            request.add_header(
                "Authorization", f"Bearer {local_settings['OPERATOR_API_KEY']}"
            )
        while True:
            try:
                with urlopen(request, timeout=5) as response:
                    if response.status != 200:
                        raise RuntimeError(f"{label} returned {response.status}")
                break
            except (OSError, URLError):
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"{label} did not become ready") from None
                time.sleep(1)
        print(f"{label} HTTP 200", flush=True)
    query = urlencode({"query": 'up{job="registry"}'})
    request = f"http://127.0.0.1:{ports['prometheus']}/api/v1/query?{query}"
    while True:
        with urlopen(request, timeout=5) as response:
            samples = json.load(response)["data"]["result"]
        if any(sample["value"][-1] == "1" for sample in samples):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError(
                "Prometheus could not scrape authenticated Registry metrics"
            )
        time.sleep(1)
    print("prometheus Registry scrape up=1", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("up", "down", "check"))
    parser.add_argument("project")
    args = parser.parse_args()
    if not re.fullmatch(r"ingen-week7-[a-z0-9][a-z0-9-]{0,30}", args.project):
        parser.error("expected an isolated ingen-week7- project name")
    ports: dict[str, int] = json.loads(
        os.environ.get("W07_PORTS", json.dumps(DEFAULT_PORTS))
    )
    run = ROOT / ".week7" / "local" / args.project
    if args.action == "check":
        verify(ports, run)
        return

    if args.action == "up":
        prepare(run)
    if not (run / "compose.env").is_file():
        return
    compose = [
        "docker",
        "compose",
        "--project-name",
        args.project,
        "--env-file",
        str(run / "compose.env"),
    ]
    for path in COMPOSE_FILES:
        compose.extend(("-f", path))
    environment = {
        **os.environ,
        "W07_DOCKER_NETWORK": os.environ.get("W07_NETWORK", f"{args.project}-network"),
        "ARTIFACT_PUBLIC_KEYS_DIR": str(run / "public"),
        "W05_RUN_DIR": str(run),
        "W06_BUILD_SHA": hashlib.sha256(args.project.encode()).hexdigest()[:12],
        "REGISTRY_PORT": str(ports["registry"]),
        "CONTROLLER_PORT": str(ports["controller"]),
        "W05_PROMETHEUS_PORT": str(ports["prometheus"]),
        "W05_GRAFANA_PORT": str(ports["grafana"]),
    }
    # A shell's earlier Compose settings must not override generated credentials.
    for name in (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "MINIO_ROOT_USER",
        "MINIO_ROOT_PASSWORD",
        "OPERATOR_API_KEY",
        "EVALUATOR_API_KEY",
        "ARTIFACT_BUCKET",
    ):
        environment.pop(name, None)

    if args.action == "down":
        subprocess.run([*compose, "down"], cwd=ROOT, env=environment, check=True)
        return
    try:
        subprocess.run(
            [*compose, "up", "-d", "--build", "--wait", "postgres", "minio"],
            cwd=ROOT,
            env=environment,
            check=True,
        )
        subprocess.run(
            [
                *compose,
                "run",
                "--rm",
                "--no-deps",
                "--build",
                "registry",
                "alembic",
                "upgrade",
                "head",
            ],
            cwd=ROOT,
            env=environment,
            check=True,
        )
        subprocess.run(
            [*compose, "up", "-d", "--build", "--wait"],
            cwd=ROOT,
            env=environment,
            check=True,
        )
        verify(ports, run)
    except (RuntimeError, subprocess.CalledProcessError):
        subprocess.run([*compose, "down"], cwd=ROOT, env=environment, check=False)
        raise


if __name__ == "__main__":
    main()
