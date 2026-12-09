"""Read Registry public Ed25519 keys from a local directory or a cloud secret."""

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import TypeAdapter

from agent.artifacts import HexDigest
from agent.verify import key_id, load_trust
from services.registry.config import Settings

trust_map = TypeAdapter(dict[HexDigest, str])


def load_registry_trust(settings: Settings) -> dict[str, Ed25519PublicKey]:
    if settings.artifact_trust_bundle is None:
        return (
            load_trust(settings.artifact_trust_dir)
            if settings.artifact_trust_dir
            else {}
        )

    pem_by_id = trust_map.validate_json(
        settings.artifact_trust_bundle.get_secret_value()
    )
    trusted: dict[str, Ed25519PublicKey] = {}
    for expected_id, pem in pem_by_id.items():
        try:
            key = load_pem_public_key(pem.encode())
        except UnsupportedAlgorithm as error:
            raise ValueError("Unsupported artifact signing key") from error
        if not isinstance(key, Ed25519PublicKey) or key_id(key) != expected_id:
            raise ValueError("Trust bundle key type or fingerprint does not match")
        trusted[expected_id] = key
    return trusted
