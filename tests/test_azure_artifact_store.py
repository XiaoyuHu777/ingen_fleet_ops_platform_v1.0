"""Verify the Blob contract with an isolated client and no Azure account."""

import json
from unittest.mock import MagicMock, patch
from uuid import UUID

import pytest
from azure.core import MatchConditions
from azure.core.exceptions import (
    ClientAuthenticationError,
    ResourceExistsError,
    ResourceModifiedError,
    ResourceNotFoundError,
)
from azure.storage.blob import ContainerClient
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import SecretStr, ValidationError

from agent.verify import key_id
from services.registry.artifact_store import MEDIA_TYPE, StoreUnavailable
from services.registry.artifact_trust import load_registry_trust
from services.registry.azure_store import AzureArtifactStore
from services.registry.config import Settings
from services.registry.database import database_url

DIGEST = "b" * 64


@pytest.fixture
def azure_settings() -> Settings:
    return Settings(
        _env_file=None,
        postgres_db="test",
        postgres_user="test",
        postgres_password=SecretStr("local-fixture"),
        postgres_sslmode="verify-full",
        artifact_store_backend="azure",
        azure_storage_account_url="https://ingenfixture.blob.core.windows.net",
        azure_storage_container="artifacts",
        azure_client_id=UUID(int=1),
    )


def test_cloud_settings_select_identity_and_postgres_tls(
    azure_settings: Settings,
) -> None:
    with (
        patch("services.registry.azure_store.ManagedIdentityCredential") as credential,
        patch("services.registry.azure_store.ContainerClient") as container,
    ):
        store = AzureArtifactStore.from_settings(azure_settings)
        store.probe()
    assert credential.call_args.kwargs["client_id"] == str(
        azure_settings.azure_client_id
    )
    assert credential.call_args.kwargs["retry_total"] == 0
    assert container.call_args.args == (
        azure_settings.azure_storage_account_url,
        "artifacts",
    )
    assert container.call_args.kwargs["credential"] is credential.return_value
    container.return_value.get_container_properties.assert_called_once_with(timeout=2)
    assert database_url(azure_settings).query == {
        "sslmode": "verify-full",
        "sslrootcert": "system",
    }


def test_cloud_storage_rejects_a_foreign_endpoint(azure_settings: Settings) -> None:
    values = azure_settings.model_dump()
    values["azure_storage_account_url"] = "https://fixture.example.test"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_store_uses_create_only_and_exact_byte_ranges() -> None:
    container = MagicMock(spec=ContainerClient)
    blob = container.get_blob_client.return_value
    blob.get_blob_properties.return_value.size = 4
    blob.get_blob_properties.return_value.etag = '"original"'
    blob.download_blob.return_value.readall.side_effect = [b"data", b"at"]
    store = AzureArtifactStore(container, 2)

    store.put(DIGEST, b"data")
    container.get_blob_client.assert_called_with(f"sha256/{DIGEST}/artifact.tar")
    assert blob.upload_blob.call_args.kwargs["overwrite"] is False
    assert (
        blob.upload_blob.call_args.kwargs["content_settings"].content_type == MEDIA_TYPE
    )
    assert store.existing(DIGEST) == b"data"
    blob.download_blob.assert_called_with(
        offset=0,
        length=4,
        etag='"original"',
        match_condition=MatchConditions.IfNotModified,
        timeout=2,
    )
    assert store.read(DIGEST, 1, 2) == b"at"
    assert blob.download_blob.call_args.kwargs["offset"] == 1
    assert blob.download_blob.call_args.kwargs["length"] == 2


def test_store_distinguishes_missing_blob_from_dependency_failures() -> None:
    container = MagicMock(spec=ContainerClient)
    blob = container.get_blob_client.return_value
    store = AzureArtifactStore(container, 2)
    missing_blob = ResourceNotFoundError("missing")
    missing_blob.__dict__["error_code"] = "BlobNotFound"
    blob.get_blob_properties.side_effect = missing_blob
    assert store.existing(DIGEST) is None

    blob.get_blob_properties.side_effect = ResourceNotFoundError("container missing")
    with pytest.raises(StoreUnavailable, match="container"):
        store.existing(DIGEST)
    blob.get_blob_properties.side_effect = ClientAuthenticationError("denied")
    with pytest.raises(StoreUnavailable, match="inspect"):
        store.existing(DIGEST)
    blob.upload_blob.side_effect = ResourceExistsError("already exists")
    with pytest.raises(StoreUnavailable, match="store"):
        store.put(DIGEST, b"data")
    blob.download_blob.side_effect = ResourceModifiedError("etag changed")
    with pytest.raises(StoreUnavailable, match="download"):
        store.read(DIGEST, 1, 2)
    blob.download_blob.side_effect = None
    blob.download_blob.return_value.readall.return_value = b"a"
    with pytest.raises(StoreUnavailable, match="incomplete"):
        store.read(DIGEST, 1, 2)


def test_trust_bundle_requires_matching_public_key_ids(
    azure_settings: Settings,
) -> None:
    key = Ed25519PrivateKey.generate().public_key()
    pem = key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
    fingerprint = key_id(key)
    azure_settings.artifact_trust_bundle = SecretStr(json.dumps({fingerprint: pem}))
    assert key_id(load_registry_trust(azure_settings)[fingerprint]) == fingerprint
    azure_settings.artifact_trust_bundle = SecretStr(json.dumps({DIGEST: pem}))
    with pytest.raises(ValueError, match="fingerprint"):
        load_registry_trust(azure_settings)
