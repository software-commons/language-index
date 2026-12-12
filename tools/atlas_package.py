"""Build a deterministic offline Atlas candidate from one SCES-qualified selection.

The generated files remain local build artifacts until the exact release decision
and owner authorization approve their digests.
"""

import argparse
from hashlib import sha256
from pathlib import Path
from collections import defaultdict
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlas_consumer import Package, decode, encode, require
from features import FeatureRegistry
from index import Index, git_blob_id, git_blobs, read
from obligations import Ledger
from observations import ObservationRegistry
from relationships import RelationshipRegistry


FROZEN_LEDGER_SETS = (
    "registry/entities", "registry/candidates", "registry/coverage",
    "ontology/v1", "research/obligations/v1",
    "sces/records/claim", "sces/records/disposition",
)
FROZEN_LEDGER_FILES = (
    "schemas/domain/ontology-v1.schema.json",
    "schemas/domain/obligation-v1.schema.json",
    "schemas/domain/atlas-consumer-v1.schema.json",
    "schemas/domain/atlas-definitions-v1.schema.json",
    "tools/index.py", "tools/ontology.py", "tools/obligations.py",
    "tools/atlas_package.py", "tools/atlas_consumer.py",
)


def _current_blobs(root, directory):
    base = root.joinpath(*directory.split("/"))
    if not base.exists():
        return {}
    require(base.is_dir() and base.resolve() == base,
            f"Missing or linked ledger input directory: {directory}")
    result = {}
    for path in sorted(base.rglob("*")):
        require(path.resolve() == path, f"Linked ledger input: {path}")
        if path.is_dir():
            continue
        require(path.is_file(), f"Non-file ledger input: {path}")
        result[path.relative_to(root).as_posix()] = git_blob_id(path.read_bytes())
    return result


def freeze_ledger_inputs(index, report, ledger):
    """Bind every coverage input except the later active selection to source_commit."""
    root = index.root
    commit = report["source_commit"]
    for directory in FROZEN_LEDGER_SETS:
        require(_current_blobs(root, directory) == git_blobs(root, commit, directory),
                f"Ledger input set differs from frozen source: {directory}")
    for name in FROZEN_LEDGER_FILES:
        path = root.joinpath(*name.split("/"))
        frozen = git_blobs(root, commit, name)
        require(path.is_file() and path.resolve() == path and
                frozen.get(name) == git_blob_id(path.read_bytes()),
                f"Ledger control differs from frozen source: {name}")
    artifacts = set()
    for assessment in ledger.assessments.values():
        artifacts.update(item["artifact"] for item in assessment["search"])
        if assessment["review"] is not None:
            artifacts.add(assessment["review"]["artifact"])
    by_directory = defaultdict(set)
    for name in artifacts:
        by_directory[name.rsplit("/", 1)[0]].add(name)
    for directory, names in by_directory.items():
        frozen = git_blobs(root, commit, directory)
        for name in names:
            path = root.joinpath(*name.split("/"))
            require(path.is_file() and path.resolve() == path and
                    frozen.get(name) == git_blob_id(path.read_bytes()),
                    f"Research receipt differs from frozen source: {name}")
    selection = {(ref["id"], ref["revision"]) for ref in report["claims"]}
    require(ledger.selection == selection,
            "Later active publication selection differs from qualified report")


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


def selected_definitions(index, report, ontology, observation_registry,
                         selected_observations, selected_relationships):
    """Carry the exact definitions needed to interpret selected domain rows."""
    needed = {"metrics": set(), "applications": set(), "industries": set()}
    methods = set()
    for row in selected_observations:
        needed["metrics"].add(row["metric"])
        if "industry" in row:
            needed["industries"].add(row["industry"])
        methods.add((row["method"]["id"], row["method"]["revision"]))
    for row in selected_relationships:
        for field, collection in (("application", "applications"),
                                  ("industry", "industries")):
            if field in row:
                needed[collection].add(row[field])
    definitions = {}
    for collection, identifiers in needed.items():
        closure = set()
        for identifier in identifiers:
            while identifier is not None and identifier not in closure:
                require(identifier in ontology.terms[collection],
                        f"Selected {collection} definition is missing: {identifier}")
                closure.add(identifier)
                identifier = ontology.terms[collection][identifier].get("parent")
        definitions[collection] = [ontology.terms[collection][identifier]
                                   for identifier in sorted(closure)]
    frozen_methods = git_blobs(index.root, report["source_commit"], "research/methods")
    definitions["methods"] = []
    for identifier, revision in sorted(methods):
        method = observation_registry.methods[(identifier, revision)]
        name = f"research/methods/{identifier}--{revision}.json"
        path = index.root / name
        require(path.is_file() and path.resolve() == path and
                frozen_methods.get(name) == git_blob_id(path.read_bytes()),
                f"Selected method definition differs from frozen source: {name}")
        definitions["methods"].append(method)
    return {"schema": "atlas-definitions-v1", "release": report["release"],
            "source_commit": report["source_commit"],
            "ontology_version": "ontology-v1", **definitions}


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
    ledger = Ledger(root, index=index, ontology=features.ontology)
    freeze_ledger_inputs(index, report, ledger)
    definitions = selected_definitions(index, report, features.ontology, observations,
                                       selected_observations,
                                       selected_relationships + provisional)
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
        "coverage": ledger.coverage(),
        "evidence": evidence_catalog(index, report),
        "definitions": definitions,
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
