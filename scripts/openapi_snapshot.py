"""Export both service contracts or check the committed snapshots."""

import argparse
import json
from pathlib import Path

from pydantic import SecretStr

from services.controller.app import create_app as create_controller_app
from services.controller.config import ControllerSettings
from services.registry.app import create_app
from services.registry.config import Settings

SNAPSHOT = Path("docs/openapi-v1.json")
CONTROLLER_SNAPSHOT = Path("docs/openapi-controller-v1.json")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    settings = Settings(
        _env_file=None,
        postgres_db="schema",
        postgres_user="schema",
        postgres_password=SecretStr("schema-only"),
        minio_root_user="schema",
        minio_root_password=SecretStr("schema-only"),
    )
    controller = ControllerSettings(
        _env_file=None,
        postgres_db="schema",
        postgres_user="schema",
        postgres_password=SecretStr("schema-only"),
    )
    for path, app in (
        (SNAPSHOT, create_app(settings)),
        (CONTROLLER_SNAPSHOT, create_controller_app(controller, start_worker=False)),
    ):
        spec = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
        if args.check:
            if not path.exists() or path.read_text() != spec:
                raise SystemExit(
                    f"{path} is stale. Run python -m scripts.openapi_snapshot."
                )
        else:
            path.write_text(spec)


if __name__ == "__main__":
    main()
