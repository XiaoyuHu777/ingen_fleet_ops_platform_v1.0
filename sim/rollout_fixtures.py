"""Evaluate a separately signed rollout candidate with the same model bytes."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agent.artifacts import MAX_BUNDLE_BYTES, Manifest, canonical_json, read_archive
from agent.verify import BUNDLE_MEMBERS, load_trust, verify_bundle
from pipeline.sign import sign_package


def prepare(
    baseline: Path,
    candidate_version: str,
    trust: Path,
    signing_key: Path,
    golden: Path,
    output: Path,
) -> None:
    with baseline.open("rb") as stream:
        original = stream.read(MAX_BUNDLE_BYTES + 1)
    trusted = load_trust(trust)
    verified = verify_bundle(original, trusted)
    if candidate_version == verified.manifest.version:
        raise ValueError("The candidate must have a different signed model version")
    metadata = verified.manifest.model_dump()
    metadata["version"] = candidate_version
    manifest = Manifest.model_validate(metadata)

    output.mkdir(parents=True, mode=0o700)
    (output / "baseline.tar").write_bytes(original)
    candidate = output / "candidate.tar"
    files = read_archive(original, BUNDLE_MEMBERS)
    with TemporaryDirectory(dir=output) as package_dir:
        package = Path(package_dir)
        (package / "manifest.json").write_bytes(canonical_json(manifest))
        (package / "payload.tar").write_bytes(files["payload.tar"])
        sign_package(package, signing_key, candidate)
    verify_bundle(candidate.read_bytes(), trusted)

    # Evaluate in separate Python processes to measure each artifact's peak RSS.
    for role in ("baseline", "candidate"):
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pipeline.evaluate",
                str(output / f"{role}.tar"),
                "--trust",
                str(trust),
                "--golden",
                str(golden),
                "--out",
                str(output / role),
            ],
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate-version", default="1.0.1")
    parser.add_argument("--trust", type=Path, required=True)
    parser.add_argument("--signing-key", type=Path, required=True)
    parser.add_argument("--golden", type=Path, default=Path("eval/golden"))
    parser.add_argument("--out", type=Path, required=True, help="New fixture directory")
    args = parser.parse_args()
    prepare(
        args.baseline,
        args.candidate_version,
        args.trust,
        args.signing_key,
        args.golden,
        args.out,
    )


if __name__ == "__main__":
    main()
