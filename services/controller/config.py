"""Controller configuration shared by the API and its elected worker."""

from pathlib import Path

from pydantic import Field, SecretStr

from services.registry.config import DatabaseSettings


class ControllerSettings(DatabaseSettings):
    operator_api_key: SecretStr | None = None
    controller_policy_path: Path = Path("policy/rollout.yaml")
    controller_tick_seconds: float = Field(
        default=1, ge=0.1, le=60, allow_inf_nan=False
    )
