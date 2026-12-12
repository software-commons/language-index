"""Read a pinned, offline Language Index package for Software Atlas.

This reader verifies package integrity and cross-asset references. It does not
repeat SCES qualification or turn a research coverage count into a fact.
"""

import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys

from jsonschema import Draft202012Validator


SCHEMA = "atlas-consumer-v1"
ASSETS = ("registry", "features", "observations", "relationships", "coverage", "sources")
SHA256 = re.compile(r"[0-9a-f]{64}")


class ConsumerError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise ConsumerError(message)


def _unique(pairs):
    row = {}
    for key, value in pairs:
        require(key not in row, f"Duplicate JSON key: {key}")
        row[key] = value
    return row


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                      parse_constant=lambda value: require(False, f"Invalid number: {value}"))


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def ref_key(ref):
    require(type(ref) is dict and set(ref) == {"kind", "id", "revision"} and
            ref["kind"] in {"claim", "source"} and type(ref["id"]) is str and
            type(ref["revision"]) is int and ref["revision"] > 0,
            "Invalid evidence reference")
    return ref["kind"], ref["id"], ref["revision"]


def selected_key(row):
    claim = row["claim"]
    return ref_key({"kind": "claim", "id": claim["id"], "revision": claim["revision"]})


def _date(value):
    require(type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
            "Use an ISO calendar date")
    return date.fromisoformat(value)


class Package:
    def __init__(self, manifest_path, expected_sha256):
        self.path = Path(manifest_path).resolve()
        require(type(expected_sha256) is str and SHA256.fullmatch(expected_sha256),
                "Pin the exact manifest SHA-256")
        require(self.path.is_file() and not self.path.is_symlink(), "Missing or linked manifest")
        raw = self.path.read_bytes()
        require(sha256(raw).hexdigest() == expected_sha256, "Manifest SHA-256 mismatch")
        self.manifest = decode(raw)
        schema_path = Path(__file__).resolve().parents[1] / "schemas/domain/atlas-consumer-v1.schema.json"
        schema = decode(schema_path.read_bytes())
        Draft202012Validator.check_schema(schema)
        errors = sorted(Draft202012Validator(schema).iter_errors(self.manifest),
                        key=lambda error: str(error.json_path))
        require(not errors, f"Invalid manifest: {errors[0].json_path}: {errors[0].message}" if errors else "")
        self.assets = {}
        for name in ASSETS:
            descriptor = self.manifest["artifacts"][name]
            part = PurePosixPath(descriptor["path"])
            require(not part.is_absolute() and all(bit not in {"", ".", ".."} for bit in part.parts)
                    and "\\" not in descriptor["path"], f"Unsafe {name} path")
            path = self.path.parent.joinpath(*part.parts)
            require(path.resolve().is_relative_to(self.path.parent) and path.is_file() and
                    path.resolve() == path, f"Missing or linked {name} asset")
            data = path.read_bytes()
            require(sha256(data).hexdigest() == descriptor["sha256"],
                    f"{name} asset SHA-256 mismatch")
            self.assets[name] = decode(data)
        self._validate()

    def _validate(self):
        release = self.manifest["release"]
        commit = self.manifest["source_commit"]
        registry = self.assets["registry"]
        require(type(registry) is dict and set(registry) == {"release", "entities", "claims"}
                and registry["release"]["release"] == release and
                registry["release"]["source_commit"] == commit,
                "Registry release differs from manifest")
        self.entities = {}
        for row in registry["entities"]:
            identifier = row["id"]
            require(identifier not in self.entities, "Duplicate entity in registry asset")
            self.entities[identifier] = row
        self.claims = {}
        for row in registry["claims"]:
            key = selected_key(row)
            require(key not in self.claims and row["claim"]["subject"].startswith("e-") and
                    row["claim"]["subject"][2:] in self.entities,
                    "Duplicate or foreign selected claim")
            self.claims[key] = row
        shapes = {
            "features": ("features-v1", "selected_feature_findings"),
            "observations": ("observations-v1", "selected_observations"),
            "relationships": ("relationships-v1", "selected_relationships"),
        }
        for name, (schema, field) in shapes.items():
            asset = self.assets[name]
            require(type(asset) is dict and asset.get("schema") == schema and
                    asset.get("release") == release and asset.get("source_commit") == commit and
                    type(asset.get(field)) is list,
                    f"{name} does not bind the selected release")
            for row in asset[field] + (asset.get("selected_with_provisional_targets", [])
                                       if name == "relationships" else []):
                key = ref_key(row["claim"])
                require(key in self.claims and row["subject"] in self.entities and
                        self.claims[key]["claim"]["subject"] == "e-" + row["subject"],
                        f"{name} record is not selected for its subject")
        require(self.assets["features"].get("status") == "selected-claims-projected",
                "Provisional feature payload cannot enter the Atlas package")
        coverage = self.assets["coverage"]
        require(type(coverage) is dict and coverage.get("version") == "obligation-v1" and
                "selection membership is not SCES validation" in coverage.get("scope", "") and
                type(coverage.get("statuses")) is dict and
                sum(coverage["statuses"].values()) == coverage["denominators"]["expected_obligations"],
                "Research coverage totals are invalid or mislabeled")
        sources = self.assets["sources"]
        require(type(sources) is dict and sources.get("schema") == "sces-source-catalog-v1" and
                sources.get("release") == release and sources.get("source_commit") == commit and
                type(sources.get("sources")) is list,
                "Source catalog differs from selected release")
        self.sources = {}
        for row in sources["sources"]:
            key = ref_key({"kind": "source", "id": row["id"], "revision": row["revision"]})
            require(row.get("kind") == "source" and key not in self.sources,
                    "Duplicate or malformed source record")
            self.sources[key] = row
        for row in self.claims.values():
            for edge in row["dependencies"]:
                ref = edge["basis"]
                if ref["kind"] == "source":
                    require(ref_key(ref) in self.sources,
                            "Selected claim lacks source provenance")
        for row in self.sources.values():
            for ref in row["upstream"]:
                require(ref_key(ref) in self.sources, "Source catalog lacks upstream provenance")

    def summary(self):
        return {"schema": SCHEMA, "release": self.manifest["release"],
                "source_commit": self.manifest["source_commit"],
                "entities": len(self.entities), "selected_claims": len(self.claims),
                "selected_features": len(self.assets["features"]["selected_feature_findings"]),
                "selected_observations": len(self.assets["observations"]["selected_observations"]),
                "selected_relationships": len(self.assets["relationships"]["selected_relationships"]),
                "research_coverage_scope": self.assets["coverage"]["scope"]}

    def entity(self, identifier):
        require(identifier in self.entities, "Unknown Language Index identity")
        claims = [row for key, row in sorted(self.claims.items())
                  if row["claim"]["subject"] == "e-" + identifier]
        return {"entity": self.entities[identifier], "selected_claims": claims}

    def features(self, identifier, *, feature=None, plane=None, edition=None):
        require(identifier in self.entities, "Unknown Language Index identity")
        rows = [row for row in self.assets["features"]["selected_feature_findings"]
                if row["subject"] == identifier and (feature is None or row["feature"] == feature)
                and (plane is None or row["plane"] == plane)
                and (edition is None or row["edition"] == edition)]
        return sorted(rows, key=lambda row: row["id"])

    def observations(self, identifier, *, metric=None, start=None, end=None):
        require(identifier in self.entities, "Unknown Language Index identity")
        start_day = _date(start) if start is not None else None
        end_day = _date(end) if end is not None else None
        require(start_day is None or end_day is None or start_day <= end_day,
                "Observation date filter is reversed")
        rows = []
        for row in self.assets["observations"]["selected_observations"]:
            if row["subject"] != identifier or metric is not None and row["metric"] != metric:
                continue
            period = row["period"]
            if start_day is not None and _date(period["end"]) < start_day:
                continue
            if end_day is not None and _date(period["start"]) > end_day:
                continue
            rows.append(row)
        return sorted(rows, key=lambda row: (row["period"]["start"], row["period"]["end"], row["id"]))

    def relationships(self, identifier):
        require(identifier in self.entities, "Unknown Language Index identity")
        asset = self.assets["relationships"]
        return {"selected_relationships":
                [row for row in asset["selected_relationships"] if row["subject"] == identifier],
                "selected_with_provisional_targets":
                [row for row in asset["selected_with_provisional_targets"]
                 if row["subject"] == identifier]}

    def provenance(self, claim_id, revision):
        key = ("claim", claim_id, revision)
        require(key in self.claims, "Claim is not selected in this release")
        row = self.claims[key]
        source_keys = set()
        pending = [edge["basis"] for edge in row["dependencies"] if edge["basis"]["kind"] == "source"]
        while pending:
            ref = pending.pop()
            source_key = ref_key(ref)
            if source_key in source_keys:
                continue
            source_keys.add(source_key)
            pending.extend(self.sources[source_key]["upstream"])
        return {"claim": row, "sources": [self.sources[item] for item in sorted(source_keys)],
                "premise_claims": [edge["basis"] for edge in row["dependencies"]
                                   if edge["basis"]["kind"] == "claim"],
                "qualification": self.assets["registry"]["release"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("coverage")
    commands.add_parser("entity").add_argument("id")
    features = commands.add_parser("features")
    features.add_argument("id")
    features.add_argument("--feature")
    features.add_argument("--plane")
    features.add_argument("--edition")
    observations = commands.add_parser("observations")
    observations.add_argument("id")
    observations.add_argument("--metric")
    observations.add_argument("--start")
    observations.add_argument("--end")
    commands.add_parser("relationships").add_argument("id")
    provenance = commands.add_parser("provenance")
    provenance.add_argument("claim_id")
    provenance.add_argument("revision", type=int)
    args = parser.parse_args()
    try:
        package = Package(args.manifest, args.manifest_sha256)
        if args.command == "validate":
            result = package.summary()
        elif args.command == "coverage":
            result = package.assets["coverage"]
        elif args.command == "entity":
            result = package.entity(args.id)
        elif args.command == "features":
            result = package.features(args.id, feature=args.feature, plane=args.plane,
                                      edition=args.edition)
        elif args.command == "observations":
            result = package.observations(args.id, metric=args.metric, start=args.start,
                                          end=args.end)
        elif args.command == "relationships":
            result = package.relationships(args.id)
        else:
            result = package.provenance(args.claim_id, args.revision)
        sys.stdout.buffer.write(encode(result))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Atlas consumer: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
