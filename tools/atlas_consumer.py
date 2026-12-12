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
ASSETS = ("registry", "features", "observations", "relationships", "coverage", "evidence",
          "definitions")
SHA256 = re.compile(r"[0-9a-f]{64}")
DATASET_VERSION = re.compile(
    r"(?P<major>0|[1-9][0-9]*)[.](?:0|[1-9][0-9]*)[.]"
    r"(?:0|[1-9][0-9]*)(?:-(?P<prerelease>[0-9a-z-]+(?:[.][0-9a-z-]+)*))?")
RECORD_KINDS = {"source", "claim", "dependency", "verification", "disposition", "conflict"}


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


def record_key(row):
    require(type(row) is dict and row.get("kind") in RECORD_KINDS and
            type(row.get("id")) is str and type(row.get("revision")) is int and
            row["revision"] > 0, "Malformed evidence record")
    return row["kind"], row["id"], row["revision"]


def selected_key(row):
    claim = row["claim"]
    return ref_key({"kind": "claim", "id": claim["id"], "revision": claim["revision"]})


def _date(value):
    require(type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
            "Use an ISO calendar date")
    return date.fromisoformat(value)


def parse_dataset_version(value):
    match = DATASET_VERSION.fullmatch(value)
    require(match is not None, "Invalid canonical dataset version")
    prerelease = match.group("prerelease")
    require(prerelease is None or all(
        not (part.isdigit() and len(part) > 1 and part.startswith("0"))
        for part in prerelease.split(".")), "Invalid canonical dataset version")
    return int(match.group("major")), prerelease


class Package:
    def __init__(self, manifest_path, expected_sha256):
        self.path = Path(manifest_path).absolute()
        require(type(expected_sha256) is str and SHA256.fullmatch(expected_sha256),
                "Pin the exact manifest SHA-256")
        require(self.path.is_file() and self.path.resolve() == self.path,
                "Missing or linked manifest")
        raw = self.path.read_bytes()
        require(sha256(raw).hexdigest() == expected_sha256, "Manifest SHA-256 mismatch")
        self.manifest = decode(raw)
        schema_path = Path(__file__).resolve().parents[1] / "schemas/domain/atlas-consumer-v1.schema.json"
        schema = decode(schema_path.read_bytes())
        Draft202012Validator.check_schema(schema)
        errors = sorted(Draft202012Validator(schema).iter_errors(self.manifest),
                        key=lambda error: str(error.json_path))
        require(not errors, f"Invalid manifest: {errors[0].json_path}: {errors[0].message}" if errors else "")
        self.version_major, self.version_prerelease = parse_dataset_version(
            self.manifest["dataset_version"])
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
                registry["release"]["dataset_version"] == self.manifest["dataset_version"] and
                registry["release"]["source_commit"] == commit,
                "Registry release differs from manifest")
        report = registry["release"]
        self.report = report
        require(report.get("repository") == "software-commons/language-index" and
                report.get("dataset") == "language-index" and
                report.get("schema_version") == "registry-v1" and
                report.get("policy") == "SCES-1.0" and
                report.get("outcome") == "structure-and-recorded-review-qualified" and
                report.get("synthetic") is False,
                "Registry report is not a real qualified Language Index selection")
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
        selected_refs = [ref_key(ref) for ref in report["claims"]]
        require(len(selected_refs) == len(self.claims) and set(selected_refs) == set(self.claims),
                "Registry payload differs from the qualification report's selected claims")
        shapes = {
            "features": ("features-v1", "selected_feature_findings"),
            "observations": ("observations-v1", "selected_observations"),
            "relationships": ("relationships-v1", "selected_relationships"),
        }
        for name, (schema, field) in shapes.items():
            asset = self.assets[name]
            require(type(asset) is dict and asset.get("schema") == schema and
                    asset.get("release") == release and asset.get("source_commit") == commit and
                    type(asset.get(field)) is list and bool(asset.get(field)) and
                    (name != "relationships" or
                     type(asset.get("selected_with_provisional_targets")) is list),
                    f"{name} does not bind the selected release")
            for row in asset[field] + (asset.get("selected_with_provisional_targets", [])
                                       if name == "relationships" else []):
                key = ref_key(row["claim"])
                require(key in self.claims and row["subject"] in self.entities and
                        self.claims[key]["claim"]["subject"] == "e-" + row["subject"],
                        f"{name} record is not selected for its subject")
                claim = self.claims[key]["claim"]
                predicate = ("feature-support" if name == "features" else
                             "empirical-observation" if name == "observations" else row["kind"])
                value = encode({part: item for part, item in row.items()
                                if part != "claim"}).decode("utf-8").removesuffix("\n")
                require(claim.get("predicate") == predicate and claim.get("value") == value,
                        f"{name} record differs from its selected claim")
            if name == "relationships":
                require(all(row.get("target", {}).get("status") != "provisional"
                            for row in asset["selected_relationships"]) and
                        all(row.get("target", {}).get("status") == "provisional"
                            for row in asset["selected_with_provisional_targets"]),
                        "Provisional relationship target entered the wrong partition")
        require(self.assets["features"].get("status") == "selected-claims-projected",
                "Provisional feature payload cannot enter the Atlas package")
        feature_asset = self.assets["features"]
        feature_terms = {row["id"] for row in feature_asset["feature_terms"]}
        planes = {row["id"] for row in feature_asset["planes"]}
        require(len(feature_terms) == len(feature_asset["feature_terms"]) and
                len(planes) == len(feature_asset["planes"]) and
                all("parent" not in row or row["parent"] in feature_terms
                    for row in feature_asset["feature_terms"]) and
                all(row["feature"] in feature_terms and row["plane"] in planes
                    for row in feature_asset["selected_feature_findings"]),
                "Selected feature lacks an offline definition or assessment plane")
        self.feature_definitions = {row["id"]: row for row in feature_asset["feature_terms"]}
        self.plane_definitions = {row["id"]: row for row in feature_asset["planes"]}
        coverage = self.assets["coverage"]
        require(type(coverage) is dict, "Research coverage is not an object")
        statuses = coverage.get("statuses", {})
        expected = coverage.get("denominators", {}).get("expected_obligations")
        explicit = coverage.get("explicit_assessments")
        selected_assessments = coverage.get("explicit_assessments_with_all_claims_in_active_selection")
        allowed_states = {"unperformed", "legacy-work", "investigating", "established",
                          "inapplicable", "disputed", "unavailable"}
        require(type(coverage) is dict and coverage.get("version") == "obligation-v1" and
                "selection membership is not SCES validation" in coverage.get("scope", "") and
                type(statuses) is dict and set(statuses) <= allowed_states and
                all(type(value) is int and value >= 0 for value in statuses.values()) and
                all(type(value) is int and value >= 0 for value in
                    (expected, explicit, selected_assessments)) and
                explicit <= expected and selected_assessments <= explicit and
                sum(statuses.values()) == expected,
                "Research coverage totals are invalid or mislabeled")
        families = coverage.get("by_family")
        require(type(families) is dict, "Research coverage lacks family totals")
        aggregated = {}
        for counts in families.values():
            require(type(counts) is dict and set(counts) <= allowed_states and
                    all(type(value) is int and value >= 0 for value in counts.values()),
                    "Research family coverage counts are invalid")
            for status, value in counts.items():
                aggregated[status] = aggregated.get(status, 0) + value
        require({name: count for name, count in aggregated.items() if count} ==
                {name: count for name, count in statuses.items() if count},
                "Research family coverage differs from status totals")
        if self.version_major == 1 and self.version_prerelease is None:
            require(all(coverage["statuses"].get(state, 0) == 0 for state in
                        ("unperformed", "legacy-work", "investigating")) and
                    explicit == expected and
                    selected_assessments ==
                    statuses.get("established", 0) + statuses.get("inapplicable", 0),
                    "A final v1 package cannot contain open research obligations")
            # The structural ledger has one metric key per entity/term. It has
            # no declared research cutoff or source/period inventory, so even
            # terminal counts cannot prove earliest-to-cutoff historical work.
            # No payload field can safely waive this until a frozen, separately
            # reviewed temporal-coverage contract and validator exist.
            raise ConsumerError(
                "A final v1 package requires an independently reviewed temporal "
                "research-window and source-frame inventory; that contract is pending")
        evidence = self.assets["evidence"]
        require(type(evidence) is dict and evidence.get("schema") == "sces-evidence-catalog-v1" and
                evidence.get("release") == release and evidence.get("source_commit") == commit and
                evidence.get("scope") ==
                "archival evidence metadata; inclusion is not selected factual knowledge" and
                type(evidence.get("records")) is list,
                "Evidence catalog differs from selected release")
        self.evidence = {}
        self.dependencies = {}
        for row in evidence["records"]:
            key = record_key(row)
            require(key not in self.evidence, "Duplicate evidence record")
            self.evidence[key] = row
            if key[0] == "dependency":
                claim = ref_key(row["claim"])
                self.dependencies.setdefault(claim, []).append(row)
        for row in self.claims.values():
            claim_key = selected_key(row)
            require(self.evidence.get(claim_key) == row["claim"],
                    "Selected claim differs from frozen evidence catalog")
            require(sorted(encode(edge) for edge in self.dependencies.get(claim_key, [])) ==
                    sorted(encode(edge) for edge in row["dependencies"]),
                    "Selected claim bundle omits or changes a frozen dependency")
            for edge in row["dependencies"]:
                require(self.evidence.get(record_key(edge)) == edge and
                        ref_key(edge["basis"]) in self.evidence,
                        "Selected claim lacks frozen dependency provenance")
        observations = {row["id"]: row for row in
                        self.assets["observations"]["selected_observations"]}
        require(len(observations) == len(self.assets["observations"]["selected_observations"]),
                "Duplicate selected observation ID")
        for row in observations.values():
            selected = self.claims[ref_key(row["claim"])]
            premises = {ref_key(edge["basis"]) for edge in selected["dependencies"]
                        if edge.get("relation") == "premise" and
                        edge["basis"]["kind"] == "claim"}
            for input_id in row.get("input_observations", []):
                require(input_id in observations and
                        ref_key(observations[input_id]["claim"]) in premises,
                        "Derived input lacks a selected direct premise")
        for key, row in self.evidence.items():
            if key[0] == "source":
                for ref in row["upstream"]:
                    require(ref_key(ref) in self.evidence,
                            "Evidence catalog lacks upstream provenance")
            elif key[0] == "dependency":
                require(ref_key(row["claim"]) in self.evidence and
                        ref_key(row["basis"]) in self.evidence,
                        "Evidence catalog has an incomplete dependency")
            elif key[0] in {"verification", "disposition"}:
                target = row["claim"] if key[0] == "verification" else row["target"]
                require(ref_key(target) in self.evidence,
                        "Evidence catalog has an incomplete review target")
        definitions = self.assets["definitions"]
        definition_schema = decode((Path(__file__).resolve().parents[1] /
                                    "schemas/domain/atlas-definitions-v1.schema.json").read_bytes())
        Draft202012Validator.check_schema(definition_schema)
        definition_errors = sorted(Draft202012Validator(definition_schema).iter_errors(definitions),
                                   key=lambda error: str(error.json_path))
        require(not definition_errors,
                f"Invalid definitions asset: {definition_errors[0].message}"
                if definition_errors else "")
        require(definitions["release"] == release and definitions["source_commit"] == commit,
                "Definitions asset differs from selected release")
        terms = {}
        for collection, kind in (("metrics", "metric"), ("applications", "application"),
                                 ("industries", "industry")):
            rows = definitions[collection]
            mapped = {row["id"]: row for row in rows}
            require(len(mapped) == len(rows) and
                    all(row["kind"] == kind and
                        ("parent" not in row or row["parent"] in mapped)
                        for row in rows),
                    f"Incomplete or duplicate {collection} definitions")
            terms[collection] = mapped
        methods = {(row["id"], row["revision"]): row for row in definitions["methods"]}
        require(len(methods) == len(definitions["methods"]) and
                all(ref["kind"] == "source" and ref_key(ref) in self.evidence
                    for row in methods.values()
                    for ref in row["source_refs"]),
                "Incomplete or duplicate method definitions")
        self.term_definitions = terms
        self.method_definitions = methods
        for row in self.assets["observations"]["selected_observations"]:
            method = row["method"]
            require(row["metric"] in terms["metrics"] and
                    (method["id"], method["revision"]) in methods and
                    ("industry" not in row or row["industry"] in terms["industries"]),
                    "Selected observation lacks an offline method, metric, or industry definition")
        for row in (self.assets["relationships"]["selected_relationships"] +
                    self.assets["relationships"]["selected_with_provisional_targets"]):
            require(("application" not in row or
                     row["application"] in terms["applications"]) and
                    ("industry" not in row or row["industry"] in terms["industries"]),
                    "Selected relationship lacks an offline application or industry definition")

    def summary(self):
        return {"schema": SCHEMA, "release": self.manifest["release"],
                "dataset_version": self.manifest["dataset_version"],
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

    def lookup(self, query):
        require(type(query) is str and query.strip(), "Lookup text is required")
        needle = query.casefold()
        matches = []
        for row in self.entities.values():
            names = [row["id"], row["name"],
                     *(alias["name"] for alias in row.get("aliases", []))]
            if any(needle in value.casefold() for value in names):
                matches.append({"id": row["id"], "kind": row.get("kind"),
                                "name": row["name"]})
        return sorted(matches, key=lambda row: row["id"])

    def history(self, identifier):
        require(identifier in self.entities, "Unknown Language Index identity")
        historical = [row for row in self.claims.values()
                      if row["claim"]["subject"] == "e-" + identifier and
                      row["claim"].get("predicate") == "language-history"]
        related = []
        for row in self.entities.values():
            for edge in row.get("relations", []):
                if (edge["type"] in {"edition-of", "dialect-of", "derived-from", "forked-from",
                                     "supersedes", "split-from", "merged-from"} and
                        edge["target"].get("id") == identifier):
                    related.append({"entity": row, "relation": edge})
        return {"subject": identifier,
                "historical_claims": sorted(historical, key=selected_key),
                "related_identities": sorted(related, key=lambda item: item["entity"]["id"])}

    def features(self, identifier, *, feature=None, plane=None, edition=None):
        require(identifier in self.entities, "Unknown Language Index identity")
        rows = [row for row in self.assets["features"]["selected_feature_findings"]
                if row["subject"] == identifier and (feature is None or row["feature"] == feature)
                and (plane is None or row["plane"] == plane)
                and (edition is None or row["edition"] == edition)]
        return sorted(rows, key=lambda row: row["id"])

    def definition(self, kind, identifier, revision=None):
        if kind == "feature":
            row = self.feature_definitions.get(identifier)
        elif kind == "plane":
            row = self.plane_definitions.get(identifier)
        elif kind == "method":
            require(type(revision) is int and revision > 0,
                    "Method definition requires an exact positive revision")
            row = self.method_definitions.get((identifier, revision))
        else:
            collection = {"metric": "metrics", "application": "applications",
                          "industry": "industries"}.get(kind)
            require(collection is not None, "Unknown definition kind")
            row = self.term_definitions[collection].get(identifier)
        require(row is not None, "Definition is absent from this selected package")
        return row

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
        visited = set()
        pending = [key]
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            record = self.evidence[current]
            if current[0] == "claim":
                for edge in self.dependencies.get(current, []):
                    pending.append(record_key(edge))
                    pending.append(ref_key(edge["basis"]))
            elif current[0] == "source":
                pending.extend(ref_key(ref) for ref in record["upstream"])
        claim_keys = {item for item in visited if item[0] == "claim"}
        reviews = [row for item, row in self.evidence.items()
                   if item[0] in {"verification", "disposition"} and
                   ref_key(row["claim"] if item[0] == "verification" else row["target"])
                   in claim_keys]
        return {"selected_claim": self.claims[key],
                "sources": [self.evidence[item] for item in sorted(visited) if item[0] == "source"],
                "premise_claims": [self.evidence[item] for item in sorted(claim_keys)
                                   if item != key],
                "dependencies": [self.evidence[item] for item in sorted(visited)
                                 if item[0] == "dependency"],
                "review_records": sorted(reviews, key=record_key),
                "archival_premises_are_not_selected":
                [item[1:] for item in sorted(claim_keys) if item not in self.claims],
                "qualification": self.report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("coverage")
    commands.add_parser("lookup").add_argument("query")
    commands.add_parser("entity").add_argument("id")
    commands.add_parser("history").add_argument("id")
    definition = commands.add_parser("definition")
    definition.add_argument("kind", choices=("feature", "plane", "metric", "application",
                                             "industry", "method"))
    definition.add_argument("id")
    definition.add_argument("--revision", type=int)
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
        elif args.command == "lookup":
            result = package.lookup(args.query)
        elif args.command == "history":
            result = package.history(args.id)
        elif args.command == "definition":
            result = package.definition(args.kind, args.id, args.revision)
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
