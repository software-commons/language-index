"""Build a deterministic offline Atlas candidate from one SCES-qualified selection.

The generated files remain local build artifacts until the exact release decision
and owner authorization approve their digests.
"""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlas_consumer import Package, decode, encode, require
from features import FeatureRegistry
from index import Index, git_blob_id, git_blobs, read
from obligations import Ledger
from observations import ObservationRegistry
from relationships import RelationshipRegistry


def evidence_catalog(index, report):
    """Copy frozen public SCES records without implying that each was selected."""
    frozen = git_blobs(index.root, report["source_commit"], "sces/records")
    records = []
    for name, oid in sorted(frozen.items()):
        path = index.root / name
        require(path.is_file() and path.resolve() == path and
                git_blob_id(path.read_bytes()) == oid,
                f"Evidence metadata differs from frozen commit: {name}")
        row = read(path)
        require(row["kind"] in {"source", "claim", "dependency", "verification",
                                "disposition", "conflict"} and
                name == f"sces/records/{row['kind']}/{row['id']}--{row['revision']}.json",
                f"Misplaced evidence metadata: {name}")
        records.append(row)
    return {"schema": "sces-evidence-catalog-v1", "release": report["release"],
            "source_commit": report["source_commit"],
            "scope": "archival evidence metadata; inclusion is not selected factual knowledge",
            "records": records}


def build(root, policy, output_dir):
    root = Path(root).resolve()
    policy = Path(policy).resolve()
    output_dir = Path(output_dir).resolve()
    build_root = root / "build"
    require(output_dir != build_root and output_dir.is_relative_to(build_root) and
            build_root.resolve() == build_root,
            "Write candidate Atlas packages below build/")
    index = Index(root)
    report, claims = index.qualified(policy)
    require(report is not None, "Atlas package requires an active SCES-qualified selection")
    features = FeatureRegistry(root)
    feature_asset = features.project(report, claims)
    require(feature_asset["status"] == "selected-claims-projected",
            "Atlas package requires selected feature findings")
    observations = ObservationRegistry(root)
    selected_observations = observations.selected(report, claims)
    require(selected_observations, "Atlas package requires selected observations")
    relationships = RelationshipRegistry(root)
    selected_relationships, provisional = relationships.selected(report, claims)
    require(selected_relationships, "Atlas package requires selected canonical relationships")
    assets = {
        "registry": decode(index.export(report, claims)),
        "features": feature_asset,
        "observations": {
            "schema": "observations-v1", "release": report["release"],
            "source_commit": report["source_commit"],
            "selected_observations": selected_observations,
            "provisional_observations": len(observations.observations) - len(selected_observations),
        },
        "relationships": {
            "schema": "relationships-v1", "release": report["release"],
            "source_commit": report["source_commit"],
            "selected_relationships": selected_relationships,
            "selected_with_provisional_targets": provisional,
            "unselected_relationships": len(relationships.relationships) -
            len(selected_relationships) - len(provisional),
        },
        "coverage": Ledger(root, index=index, ontology=features.ontology).coverage(),
        "evidence": evidence_catalog(index, report),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    descriptors = {}
    for name, value in sorted(assets.items()):
        data = encode(value)
        path = output_dir / f"{name}.json"
        require(path.resolve() == path, f"Linked output path: {path}")
        path.write_bytes(data)
        descriptors[name] = {"path": path.name, "sha256": sha256(data).hexdigest()}
    manifest = {"schema": "atlas-consumer-v1", "release": report["release"],
                "dataset_version": report["dataset_version"],
                "source_commit": report["source_commit"], "artifacts": descriptors}
    data = encode(manifest)
    manifest_path = output_dir / "manifest.json"
    require(manifest_path.resolve() == manifest_path, "Linked manifest output path")
    manifest_path.write_bytes(data)
    digest = sha256(data).hexdigest()
    Package(manifest_path, digest)
    return {"manifest": str(manifest_path), "sha256": digest,
            "release": report["release"], "dataset_version": report["dataset_version"],
            "source_commit": report["source_commit"],
            "status": "local-candidate-awaiting-exact-artifact-authorization"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = build(args.root, args.policy, args.output_dir)
        sys.stdout.buffer.write(encode(result))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Atlas package: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
