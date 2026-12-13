"""Environment-based configuration without committed credentials."""

from pathlib import Path
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    postgres_host: str = "postgres"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr
    postgres_sslmode: Literal["prefer", "require", "verify-full"] = "prefer"
    dependency_timeout_seconds: int = Field(default=2, ge=1, le=10)


class Settings(DatabaseSettings):
    operator_api_key: SecretStr | None = None
    evaluator_api_key: SecretStr | None = None
    registry_metrics_token_file: Path | None = None
    gate_policy_path: Path | None = None
    minio_endpoint: str = "minio:9000"
    minio_root_user: str | None = None
    minio_root_password: SecretStr | None = None
    minio_secure: bool = False
    artifact_store_backend: Literal["minio", "azure"] = "minio"
    azure_storage_account_url: str | None = Field(
        default=None, pattern=r"^https://[a-z0-9]{3,24}\.blob\.core\.windows\.net/?$"
    )
    azure_storage_container: str | None = Field(
        default=None, pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$"
    )
    azure_client_id: UUID | None = None
    readiness_deadline_seconds: float = Field(default=4.0, gt=0, le=4.0)
    artifact_bucket: str = Field(
        default="fleet-artifacts", pattern=r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$"
    )
    artifact_trust_dir: Path | None = None
    artifact_trust_bundle: SecretStr | None = None

    @model_validator(mode="after")
    def validate_artifact_store(self) -> Self:
        if (
            self.artifact_trust_bundle is not None
            and self.artifact_trust_dir is not None
        ):
            raise ValueError("Choose one artifact trust source")
        if self.artifact_store_backend == "minio":
            if not self.minio_root_user or not self.minio_root_password:
                raise ValueError("MinIO requires its username and password")
        elif not (
            self.azure_storage_account_url
            and self.azure_storage_container
            and self.azure_client_id
        ):
            raise ValueError("Azure Blob requires the account, container and identity")
        return self
