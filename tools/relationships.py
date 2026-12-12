"""Validate scoped language relationships and project selected SCES claims.

Structural validation does not turn a provisional target or an unselected claim
into qualified knowledge. Canonical output requires the pinned SCES selection.
"""

import argparse
from calendar import monthrange
from datetime import date
from hashlib import sha256
from pathlib import Path
import sys

# `python -I` removes the script directory from sys.path. Resolve sibling
# modules from this tool's own path rather than ambient working directories.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from jsonschema import Draft202012Validator, FormatChecker
from index import Index, encode, frozen_value, git_blob_id, git_blobs, read
from ontology import Ontology


VERSION = "relationships-v1"
KINDS = {"commercial-implementation", "commercial-utilization",
         "documented-application", "ecosystem-support"}
TARGET_KINDS = {
    "commercial-implementation": {"product"},
    "commercial-utilization": {"organization", "product", "system"},
    "documented-application": {"organization", "product", "system"},
    "ecosystem-support": {"artifact", "product", "implementation"},
}


class RelationshipError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise RelationshipError(message)


def ref_key(ref):
    return ref["id"], ref["revision"]


def reference_path(root, kind, ref):
    return root / "sces" / "records" / kind / f"{ref['id']}--{ref['revision']}.json"


def claim_value(row):
    """The exact assertion serialization; the claim reference is not self-referential."""
    return encode({field: value for field, value in row.items() if field != "claim"}).decode().removesuffix("\n")


def scope_token(value):
    """Canonically encode controlled ontology and role slugs in SCES scopes."""
    return value.replace("-", "_")


def period_scope(period):
    return period["start"].replace("-", ".") + ":" + period["end"].replace("-", ".")


def check_period(period, identifier):
    start = date.fromisoformat(period["start"])
    end = date.fromisoformat(period["end"])
    require(start <= end, f"Reversed relationship period: {identifier}")
    precision = period["precision"]
    if precision == "year":
        canonical_start = date(start.year, 1, 1)
        canonical_end = date(end.year, 12, 31)
        same_bucket = start.year == end.year
    elif precision == "month":
        canonical_start = date(start.year, start.month, 1)
        canonical_end = date(end.year, end.month, monthrange(end.year, end.month)[1])
        same_bucket = (start.year, start.month) == (end.year, end.month)
    else:
        canonical_start, canonical_end = start, end
        same_bucket = start == end
    require(start == canonical_start and end == canonical_end,
            f"Noncanonical period bounds for declared precision: {identifier}")
    if period["basis"] == "documented-point":
        require(same_bucket, f"Documented point spans precision buckets: {identifier}")
    elif period["basis"] == "source-snapshot":
        require(precision == "day" and start == end,
                f"Source snapshot requires one exact day: {identifier}")


def target_scope(target):
    return "t" + sha256(encode(target)).hexdigest()


def version_scope(value):
    # An arbitrary documented artifact version can contain characters excluded
    # by SCES scope. Hash it while retaining the exact spelling in claim.value.
    return "v" + sha256(value.encode("utf-8")).hexdigest()


def expected_scope(row):
    scope = {"period": period_scope(row["period"]),
             "period-basis": scope_token(row["period"]["basis"]),
             "period-precision": row["period"]["precision"],
             "role": scope_token(row["role"])}
    if "edition" in row:
        scope["edition"] = row["edition"]
    for term in ("application", "industry"):
        if term in row:
            scope[term] = scope_token(row[term])
    target = row.get("target")
    if row["kind"] == "commercial-implementation":
        scope["implementation"] = row.get("implementation", target_scope(target))
        scope["product"] = target_scope(target)
    elif row["kind"] == "commercial-utilization":
        scope["user"] = target_scope(target)
    elif row["kind"] == "ecosystem-support":
        scope["artifact"] = target_scope(target)
        scope["version"] = version_scope(row["artifact_version"])
    if target is not None and target["status"] == "qualified":
        scope["target-revision"] = target["revision"]
    return scope


class RelationshipRegistry:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.index = None
        self.ontology = None
        schema = read(self.root / "schemas/domain/relationships-v1.schema.json")
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema, format_checker=FormatChecker())
        self.relationships = {}
        directory = self.root / "registry" / "relationships"
        if directory.exists():
            require(directory.is_dir() and directory.resolve() == directory,
                    "Linked relationship directory")
            for path in sorted(directory.rglob("*")):
                require(path.resolve() == path, f"Linked relationship path: {path}")
                if path.is_dir():
                    continue
                require(path.suffix == ".json", f"Unexpected relationship path: {path}")
                row = read(path)
                errors = sorted(self.validator.iter_errors(row),
                                key=lambda error: list(map(str, error.path)))
                require(not errors,
                        f"Invalid relationship {path}: {errors[0].message if errors else ''}")
                identifier = row["id"]
                expected = directory / identifier[:2] / f"{identifier}.json"
                require(path == expected and identifier not in self.relationships,
                        f"Misplaced or duplicate relationship: {path}")
                self.relationships[identifier] = row
        if self.relationships:
            self.index = Index(self.root)
            self.ontology = Ontology(self.root)
            self._check_relationships()

    def _check_reference(self, kind, ref):
        path = reference_path(self.root, kind, ref)
        require(path.is_file() and path.resolve() == path,
                f"Missing or linked SCES {kind}: {ref}")
        record = read(path)
        require(all(record.get(field) == value for field, value in ref.items()),
                f"Misidentified SCES {kind}: {ref}")
        return record

    def _check_relationships(self):
        applications = self.ontology.terms["applications"]
        industries = self.ontology.terms["industries"]
        facts = set()
        for identifier, row in self.relationships.items():
            require(row["kind"] in KINDS, f"Unknown relationship kind: {identifier}")
            subject = self.index.entities.get(row["subject"])
            require(subject is not None and subject["kind"] in {"language", "dialect", "edition"},
                    f"Unknown or unsuitable relationship subject: {identifier}")
            if "edition" in row:
                edition = self.index.entities.get(row["edition"])
                require(subject["kind"] != "edition" and edition is not None and
                        edition["kind"] == "edition" and
                        any(edge["type"] == "edition-of" and
                            edge["target"] == {"id": row["subject"]}
                            for edge in edition["relations"]),
                        f"Edition does not belong to relationship subject: {identifier}")
            if "application" in row:
                require(row["application"] in applications,
                        f"Unknown application term: {identifier}")
            if "industry" in row:
                require(row["industry"] in industries,
                        f"Unknown industry term: {identifier}")
            period = row["period"]
            check_period(period, identifier)
            if row["kind"] in {"commercial-implementation", "ecosystem-support"}:
                require("application" not in row and "industry" not in row,
                        f"Implementation or support cannot assert application or industry: {identifier}")
            if row["kind"] in {"commercial-implementation", "commercial-utilization"}:
                require("commercial_context" in row,
                        f"Commercial context absent: {identifier}")
            else:
                require("commercial_context" not in row,
                        f"Noncommercial relationship has commercial context: {identifier}")
            require(("artifact_version" in row) == (row["kind"] == "ecosystem-support"),
                    f"Artifact version belongs to ecosystem support: {identifier}")
            require("implementation" not in row or row["kind"] == "commercial-implementation",
                    f"Implementation identity has wrong relationship kind: {identifier}")
            if "implementation" in row:
                implementation = self.index.entities.get(row["implementation"])
                require(implementation is not None and implementation["kind"] == "implementation",
                        f"Unknown implementation identity: {identifier}")
            sources = {ref_key(source): self._check_reference("source", source)
                       for source in row["source_refs"]}
            target = row.get("target")
            require(target is not None or row["kind"] == "documented-application",
                    f"Missing relationship target: {identifier}")
            if target is not None:
                require(target["kind"] in TARGET_KINDS[row["kind"]],
                        f"Unsuitable target kind: {identifier}")
                if target["status"] == "local":
                    entity = self.index.entities.get(target["id"])
                    require(entity is not None and entity["kind"] == "implementation",
                            f"Missing local target implementation: {identifier}")
                elif target["status"] == "qualified":
                    require(target["index"] != "software-commons/language-index",
                            f"External target points back to Language Index: {identifier}")
                    qualification = target["qualification"]
                    report_source = qualification["source_ref"]
                    require(report_source in row["source_refs"],
                            f"External qualification report is not a relationship source: {identifier}")
                    source_record = sources[ref_key(report_source)]
                    require(source_record.get("captured_sha256") == qualification["report_sha256"],
                            f"External qualification report digest mismatch: {identifier}")
                    external = {field: target[field] for field in ("index", "id", "revision")}
                    require(any(edge["type"] == "external" and edge["target"] == external and
                                edge["claim"] == target["cross_index_claim"]
                                for edge in subject["relations"]),
                            f"Qualified external target lacks entity cross-index binding: {identifier}")
                    self._check_reference("claim", target["cross_index_claim"])
                else:
                    require(target["index"] != "software-commons/language-index",
                            f"Provisional target points back to Language Index: {identifier}")
            self._check_reference("claim", row["claim"])
            identity = (row["subject"], row["kind"], row["role"],
                        frozen_value(period), frozen_value(target), row.get("application"),
                        row.get("industry"), row.get("edition"),
                        row.get("implementation"), row.get("artifact_version"),
                        row.get("commercial_context"))
            require(identity not in facts, f"Duplicate scoped relationship: {identifier}")
            facts.add(identity)

    def selected(self, report, claims):
        if not any(ref_key(row["claim"]) in claims for row in self.relationships.values()):
            return [], []
        frozen_schemas = git_blobs(self.root, report["source_commit"], "schemas/domain")
        for schema_name in ("relationships-v1.schema.json", "ontology-v1.schema.json"):
            name = f"schemas/domain/{schema_name}"
            require(frozen_schemas.get(name) == git_blob_id((self.root / name).read_bytes()),
                    f"Selected relationship schema differs from frozen source: {name}")
        frozen = git_blobs(self.root, report["source_commit"], "registry/relationships")
        frozen_terms = None
        checked_terms = set()
        selected, provisional = [], []
        for identifier, row in sorted(self.relationships.items()):
            item = claims.get(ref_key(row["claim"]))
            if item is None:
                continue
            claim = item["claim"]
            require(claim["subject"] == "e-" + row["subject"] and
                    claim["predicate"] == row["kind"] and
                    claim["value"] == claim_value(row),
                    f"Selected relationship claim mismatch: {identifier}")
            require(all(claim["scope"].get(field) == value
                        for field, value in expected_scope(row).items()),
                    f"Selected relationship scope mismatch: {identifier}")
            sources = {ref_key(edge["basis"]) for edge in item["dependencies"]
                       if edge["basis"]["kind"] == "source"}
            require({ref_key(ref) for ref in row["source_refs"]} <= sources,
                    f"Selected relationship omits exact source dependency: {identifier}")
            name = f"registry/relationships/{identifier[:2]}/{identifier}.json"
            path = self.root / name
            require(frozen.get(name) == git_blob_id(path.read_bytes()),
                    f"Selected relationship differs from frozen source: {identifier}")
            if "application" in row or "industry" in row:
                if frozen_terms is None:
                    frozen_terms = git_blobs(self.root, report["source_commit"], "ontology/v1")
                for field, plural in (("application", "applications"),
                                      ("industry", "industries")):
                    term_id = row.get(field)
                    while term_id is not None:
                        term_name = f"ontology/v1/{plural}/{term_id}.json"
                        if term_name not in checked_terms:
                            term_path = self.root / term_name
                            require(frozen_terms.get(term_name) == git_blob_id(term_path.read_bytes()),
                                    f"Selected ontology term differs from frozen source: {term_name}")
                            checked_terms.add(term_name)
                        term_id = self.ontology.terms[plural][term_id].get("parent")
            target = row.get("target")
            if target is not None and target["status"] == "qualified":
                cross_index = claims.get(ref_key(target["cross_index_claim"]))
                exact = {field: target[field] for field in ("index", "id", "revision")}
                require(cross_index is not None and
                        cross_index["claim"]["subject"] == "e-" + row["subject"] and
                        cross_index["claim"]["predicate"] == "cross-index-relationship" and
                        cross_index["claim"]["value"] == "external:" + frozen_value(exact) and
                        cross_index["claim"]["scope"].get("target-revision") == target["revision"],
                        f"External target cross-index claim is not selected: {identifier}")
            (provisional if target is not None and target["status"] == "provisional"
             else selected).append(row)
        return selected, provisional

    def export(self, policy):
        if self.index is None:
            self.index = Index(self.root)
        report, claims = self.index.qualified(policy)
        require(report is not None, "No qualified release is selected")
        selected, provisional = self.selected(report, claims)
        require(selected, "No canonical selected relationships in the qualified release")
        return {"schema": VERSION, "release": report["release"],
                "source_commit": report["source_commit"],
                "selected_relationships": selected,
                "selected_with_provisional_targets": provisional,
                "unselected_relationships": len(self.relationships) - len(selected) - len(provisional)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--policy", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    build = commands.add_parser("build")
    build.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        registry = RelationshipRegistry(args.root)
        if args.command == "validate":
            output = {"valid": True, "version": VERSION,
                      "relationships": len(registry.relationships)}
        else:
            require(args.policy is not None, "A qualified export requires --policy")
            target = args.output.resolve()
            directory = registry.root / "build"
            require(directory.resolve() == directory and target != directory and
                    target.is_relative_to(directory), "Write generated relationships below build/")
            blob = encode(registry.export(args.policy))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
            output = {"output": str(target), "sha256": sha256(blob).hexdigest()}
        sys.stdout.buffer.write(encode(output))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index relationships: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
