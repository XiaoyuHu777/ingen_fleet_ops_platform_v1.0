"""Bounded, authenticated dependency probes. No fleet data is written."""

from collections.abc import Callable
from typing import Protocol

import psycopg
import urllib3
from minio import Minio

from services.registry.config import Settings
from services.registry.database import postgres_tls


class DependencyChecks(Protocol):
    def database(self) -> None: ...

    def object_store(self) -> None: ...


def minio_client(settings: Settings) -> Minio:
    password = settings.minio_root_password
    if not settings.minio_root_user or not password:
        raise ValueError("MinIO requires its username and password")
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_root_user,
        secret_key=password.get_secret_value(),
        secure=settings.minio_secure,
        http_client=urllib3.PoolManager(
            timeout=urllib3.Timeout(
                connect=settings.dependency_timeout_seconds,
                read=settings.dependency_timeout_seconds,
            ),
            retries=False,
        ),
    )


class LiveDependencyChecks:
    def __init__(
        self, settings: Settings, object_store_probe: Callable[[], object] | None = None
    ) -> None:
        self.settings = settings
        self.object_store_probe = (
            object_store_probe
            if object_store_probe is not None
            else minio_client(settings).list_buckets
        )

    def database(self) -> None:
        statement_timeout_ms = self.settings.dependency_timeout_seconds * 1000
        tls = postgres_tls(self.settings)
        with psycopg.connect(
            host=self.settings.postgres_host,
            port=self.settings.postgres_port,
            dbname=self.settings.postgres_db,
            user=self.settings.postgres_user,
            password=self.settings.postgres_password.get_secret_value(),
            connect_timeout=self.settings.dependency_timeout_seconds,
            options=f"-c statement_timeout={statement_timeout_ms}",
            sslmode=tls["sslmode"],
            sslrootcert=tls.get("sslrootcert"),
        ) as connection:
            result = connection.execute("SELECT 1").fetchone()
            if result != (1,):
                raise RuntimeError("Unexpected database probe response")

    def object_store(self) -> None:
        self.object_store_probe()
