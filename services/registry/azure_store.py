"""Azure Blob storage for immutable signed bundles and authenticated readiness."""

from azure.core import MatchConditions
from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import ContainerClient, ContentSettings

from agent.artifacts import MAX_BUNDLE_BYTES
from services.registry.artifact_store import (
    MEDIA_TYPE,
    StoreUnavailable,
    bundle_object_name,
)
from services.registry.config import Settings


class AzureArtifactStore:
    def __init__(self, container: ContainerClient, timeout_seconds: int) -> None:
        self.container = container
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> "AzureArtifactStore":
        account = settings.azure_storage_account_url
        container = settings.azure_storage_container
        client_id = settings.azure_client_id
        if not (account and container and client_id):
            raise ValueError("Azure Blob requires the account, container and identity")
        timeout = settings.dependency_timeout_seconds
        credential = ManagedIdentityCredential(
            client_id=str(client_id),
            retry_total=0,
            connection_timeout=timeout,
            read_timeout=timeout,
        )
        client = ContainerClient(
            account,
            container,
            credential=credential,
            retry_total=0,
            connection_timeout=timeout,
            read_timeout=timeout,
        )
        return cls(client, timeout)

    def probe(self) -> None:
        self.container.get_container_properties(timeout=self.timeout_seconds)

    def existing(self, digest: str) -> bytes | None:
        blob = self.container.get_blob_client(bundle_object_name(digest))
        try:
            properties = blob.get_blob_properties(timeout=self.timeout_seconds)
        except ResourceNotFoundError as error:
            if getattr(error, "error_code", None) == "BlobNotFound":
                return None
            raise StoreUnavailable("Artifact container is unavailable") from error
        except AzureError as error:
            raise StoreUnavailable("Cannot inspect artifact in object store") from error
        if properties.size is None or not 0 < properties.size <= MAX_BUNDLE_BYTES:
            raise StoreUnavailable("Stored artifact has invalid size")
        return self._read(digest, 0, properties.size, properties.etag)

    def put(self, digest: str, data: bytes) -> None:
        blob = self.container.get_blob_client(bundle_object_name(digest))
        try:
            blob.upload_blob(
                data,
                overwrite=False,
                content_settings=ContentSettings(content_type=MEDIA_TYPE),
                timeout=self.timeout_seconds,
            )
        except AzureError as error:
            raise StoreUnavailable("Cannot store artifact") from error

    def read(self, digest: str, offset: int, length: int) -> bytes:
        return self._read(digest, offset, length)

    def _read(
        self, digest: str, offset: int, length: int, etag: str | None = None
    ) -> bytes:
        if offset < 0 or not 0 < length <= MAX_BUNDLE_BYTES:
            raise StoreUnavailable("Invalid object-store byte range")
        blob = self.container.get_blob_client(bundle_object_name(digest))
        try:
            content = blob.download_blob(
                offset=offset,
                length=length,
                etag=etag,
                match_condition=MatchConditions.IfNotModified if etag else None,
                timeout=self.timeout_seconds,
            ).readall()
        except AzureError as error:
            raise StoreUnavailable(
                "Cannot download artifact from object store"
            ) from error
        if len(content) != length:
            raise StoreUnavailable(
                "Object store returned an incomplete or unexpected range"
            )
        return content
