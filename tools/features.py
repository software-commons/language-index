"""Validate scoped feature findings and project exact selected SCES claims.

The catalog poses research questions. An absent finding is unresolved work, not
an unsupported capability. Inapplicability belongs to the obligation ledger.
"""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

from jsonschema import Draft202012Validator, FormatChecker

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from index import Index, encode, git_blob_id, git_blobs, read
from ontology import Ontology


VERSION = "features-v1"
SUPPORT = {"native", "conditional", "implementation-extension", "standard-library",
           "external-ecosystem", "unsupported"}
MOVING_REVISIONS = {"main", "master", "latest", "current", "head"}


class FeatureError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise FeatureError(message)


def ref_key(ref):
    return ref["id"], ref["revision"]


def ref_path(root, kind, ref):
    return root / "sces" / "records" / kind / f"{ref['id']}--{ref['revision']}.json"


def scope_token(value):
    """Ontology slugs have no underscores, so this is reversible."""
    return value.replace("-", "_")


def digest_token(prefix, value):
    return prefix + sha256(encode(value)).hexdigest()


def claim_value(row):
    return encode({name: value for name, value in row.items() if name != "claim"}).decode().removesuffix("\n")


def continuity_value(current, prior):
    """Exact assertion of forward continuity between two explicit editions."""
    return encode({"from_finding": prior["id"], "to_finding": current["id"],
                   "from_edition": prior["edition"], "to_edition": current["edition"],
                   "feature": current["feature"], "plane": current["plane"],
                   "support": current["support"], "provider": current.get("provider"),
                   "conditions": current["conditions"], "scope": current["scope"],
                   "negative_basis": current.get("negative_basis")}).decode().removesuffix("\n")


def continuity_scope(current, prior):
    """Scope that prevents an unrelated selected claim serving as continuity."""
    scope = expected_scope(current)
    scope.update({"from-edition": prior["edition"],
                  "to-edition": current["edition"], "continuity": "retained"})
    return scope


def expected_scope(row):
    scope = {"edition": row["edition"], "feature": scope_token(row["feature"]),
             "plane": scope_token(row["plane"]), "support": scope_token(row["support"]),
             "authority-revision": digest_token("a", row["authority"])}
    if "provider" in row:
        scope["provider"] = digest_token("p", row["provider"])
        if row["provider"]["kind"] == "implementation":
            scope["implementation"] = row["provider"]["id"]
    if "negative_basis" in row:
        scope["negative-basis"] = scope_token(row["negative_basis"])
    if row["conditions"]:
        scope["conditions"] = digest_token("c", row["conditions"])
    require(not scope.keys() & row["scope"].keys(),
            f"Feature scope conflicts with a controlled dimension: {row['id']}")
    scope.update(row["scope"])
    return scope


class FeatureRegistry:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.ontology = Ontology(self.root)
        schema_path = self.root / "schemas" / "domain" / "features-v1.schema.json"
        require(schema_path.is_file() and schema_path.resolve() == schema_path,
                "Missing or linked features-v1 schema")
        schema = read(schema_path)
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema, format_checker=FormatChecker())
        self.findings = {}
        directory = self.root / "registry" / "features"
        if directory.exists():
            require(directory.is_dir() and directory.resolve() == directory,
                    "Linked feature directory")
            for path in sorted(directory.rglob("*")):
                require(path.resolve() == path, f"Linked feature path: {path}")
                if path.is_dir():
                    continue
                require(path.suffix == ".json", f"Unexpected feature path: {path}")
                row = read(path)
                errors = sorted(self.validator.iter_errors(row),
                                key=lambda error: list(map(str, error.path)))
                require(not errors,
                        f"Invalid feature {path}: {errors[0].message if errors else ''}")
                identifier = row["id"]
                require(path == directory / identifier[:2] / f"{identifier}.json" and
                        identifier not in self.findings,
                        f"Misplaced or duplicate feature finding: {path}")
                self.findings[identifier] = row
        self.index = Index(self.root) if self.findings else None
        self._check_findings()

    def _check_reference(self, kind, ref):
        path = ref_path(self.root, kind, ref)
        require(path.is_file() and path.resolve() == path,
                f"Missing or linked SCES {kind}: {ref}")
        record = read(path)
        require(all(record.get(field) == value for field, value in ref.items()),
                f"Misidentified SCES {kind}: {ref}")
        return record

    def _check_findings(self):
        terms = self.ontology.terms["features"]
        facts = set()
        channels = {}
        for identifier, row in self.findings.items():
            require(row["support"] in SUPPORT, f"Unknown support kind: {identifier}")
            subject = self.index.entities.get(row["subject"])
            require(subject is not None and subject["kind"] in {"language", "dialect", "edition"},
                    f"Unknown or unsuitable feature subject: {identifier}")
            edition_id = row["edition"]
            if subject["kind"] == "edition":
                require(edition_id == row["subject"],
                        f"Edition subject cannot inherit another edition's finding: {identifier}")
            elif edition_id != "unversioned":
                edition = self.index.entities.get(edition_id)
                require(edition is not None and edition["kind"] == "edition" and
                        any(edge["type"] == "edition-of" and
                            edge["target"] == {"id": row["subject"]}
                            for edge in edition["relations"]),
                        f"Feature edition does not belong to subject: {identifier}")
            term = terms.get(row["feature"])
            require(term is not None and row["plane"] in term["planes"],
                    f"Unknown feature or unsuitable assessment plane: {identifier}")
            require(row["authority"]["source_ref"] in row["source_refs"],
                    f"Authority source absent from feature provenance: {identifier}")
            require(row["authority"]["document_revision"].strip().casefold() not in MOVING_REVISIONS,
                    f"Feature authority needs an exact document revision: {identifier}")
            for source in row["source_refs"]:
                self._check_reference("source", source)
            self._check_reference("claim", row["claim"])
            provider = row.get("provider")
            if provider is not None:
                provider_revision = provider.get("version", provider.get("revision"))
                require(provider_revision.strip().casefold() not in MOVING_REVISIONS,
                        f"Feature provider needs an exact version or revision: {identifier}")
            if row["support"] == "implementation-extension":
                require(provider is not None and provider["kind"] == "implementation",
                        f"Implementation extension needs an implementation provider: {identifier}")
                implementation = self.index.entities.get(provider["id"])
                require(implementation is not None and implementation["kind"] == "implementation" and
                        any(edge["type"] == "implemented-by" and
                            edge["target"] == {"id": provider["id"]}
                            for edge in subject["relations"]),
                        f"Extension provider lacks an implemented-by relation: {identifier}")
            if row["support"] == "native":
                require(not row["conditions"],
                        f"Conditional native capability needs a conditional support record: {identifier}")
            if row["support"] == "conditional":
                require(row["conditions"], f"Conditional support needs conditions: {identifier}")
            if row["support"] == "unsupported":
                require("negative_basis" in row,
                        f"Unsupported capability needs an explicit negative basis: {identifier}")
            else:
                require("negative_basis" not in row,
                        f"Negative basis belongs only to unsupported capability: {identifier}")
            expected_scope(row)
            channel = ((provider["kind"], encode(provider)) if provider is not None
                       else ("language", None))
            fact = (row["subject"], edition_id, row["feature"], row["plane"],
                    channel, encode(row["conditions"]),
                    encode(row["scope"]))
            require(fact not in facts,
                    f"Conflicting or duplicate scoped feature finding: {identifier}")
            facts.add(fact)
            channel_key = (row["subject"], edition_id, row["feature"], row["plane"], channel)
            for other in channels.get(channel_key, []):
                if "unsupported" in {row["support"], other["support"]} and \
                        row["support"] != other["support"]:
                    boundaries = {"profile", "configuration", "platform", "mode"}
                    disjoint = any(name in row["scope"] and name in other["scope"] and
                                   row["scope"][name] != other["scope"][name]
                                   for name in boundaries)
                    require(disjoint,
                            f"Unbounded unsupported finding conflicts with support: {identifier}")
            channels.setdefault(channel_key, []).append(row)
            continuity = row.get("continuity")
            if continuity is not None:
                prior = self.findings.get(continuity["from"])
                require(prior is not None and prior["id"] != identifier and
                        row["edition"] != "unversioned" and
                        prior["edition"] != "unversioned" and
                        prior["edition"] != row["edition"] and
                        all(row[field] == prior[field] for field in
                            ("subject", "feature", "plane", "support")) and
                        row.get("provider") == prior.get("provider") and
                        row["conditions"] == prior["conditions"] and
                        row["scope"] == prior["scope"] and
                        row.get("negative_basis") == prior.get("negative_basis"),
                        f"Continuity must link the same scoped feature across explicit editions: {identifier}")
                basis = self._check_reference("claim", continuity["basis_claim"])
                require(basis.get("subject") == "e-" + row["subject"] and
                        continuity["basis_claim"] != row["claim"] and
                        continuity["basis_claim"] != prior["claim"],
                        f"Continuity basis must be a distinct claim for this subject: {identifier}")
        done = set()
        for start in self.findings:
            active = set()
            stack = [(start, False)]
            while stack:
                current, exiting = stack.pop()
                if exiting:
                    active.remove(current)
                    done.add(current)
                elif current not in done:
                    require(current not in active, f"Cyclic feature continuity: {current}")
                    active.add(current)
                    stack.append((current, True))
                    continuity = self.findings[current].get("continuity")
                    if continuity and continuity["from"] not in done:
                        stack.append((continuity["from"], False))

    def selected(self, report, claims):
        """Verify the entire feature contract at the frozen source before projection."""
        frozen_terms = git_blobs(self.root, report["source_commit"], "ontology/v1/features")
        frozen_planes = git_blobs(self.root, report["source_commit"], "ontology/v1/planes.json")
        frozen_schemas = git_blobs(self.root, report["source_commit"], "schemas/domain")
        for name in ("features-v1.schema.json", "ontology-v1.schema.json"):
            path = self.root / "schemas" / "domain" / name
            require(frozen_schemas.get(f"schemas/domain/{name}") == git_blob_id(path.read_bytes()),
                    f"Selected feature schema differs from frozen source: {name}")
        current_terms = {f"ontology/v1/features/{identifier}.json":
                         git_blob_id((self.root / "ontology" / "v1" / "features" /
                                      f"{identifier}.json").read_bytes())
                         for identifier in self.ontology.terms["features"]}
        require(frozen_terms == current_terms,
                "Feature catalog differs from frozen source")
        planes_name = "ontology/v1/planes.json"
        require(frozen_planes.get(planes_name) == git_blob_id((self.root / planes_name).read_bytes()),
                "Assessment-plane catalog differs from frozen source")
        selected_by_id = {identifier: row for identifier, row in self.findings.items()
                          if ref_key(row["claim"]) in claims}
        if not selected_by_id:
            return [], set(), set()
        frozen = git_blobs(self.root, report["source_commit"], "registry/features")
        selected = []
        used_terms = set()
        used_planes = set()
        for identifier, row in sorted(selected_by_id.items()):
            item = claims[ref_key(row["claim"])]
            claim = item["claim"]
            require(claim["subject"] == "e-" + row["subject"] and
                    claim["predicate"] == "feature-support" and
                    claim["value"] == claim_value(row) and
                    claim["scope"] == expected_scope(row),
                    f"Selected feature claim or scope mismatch: {identifier}")
            required_polarity = ({"documented-absence", "observed-absence"}
                                 if row["support"] == "unsupported" else {"affirmative"})
            require(claim["polarity"] in required_polarity,
                    f"Selected feature polarity disagrees with support kind: {identifier}")
            if row["support"] == "unsupported":
                require((row["negative_basis"] == "explicit-authority" and
                         claim["polarity"] == "documented-absence") or
                        (row["negative_basis"] == "controlled-observation" and
                         claim["polarity"] == "observed-absence"),
                        f"Negative basis and claim polarity disagree: {identifier}")
            sources = {ref_key(edge["basis"]) for edge in item["dependencies"]
                       if edge["basis"]["kind"] == "source"}
            require({ref_key(ref) for ref in row["source_refs"]} <= sources,
                    f"Selected feature omits exact source dependency: {identifier}")
            name = f"registry/features/{identifier[:2]}/{identifier}.json"
            require(frozen.get(name) == git_blob_id((self.root / name).read_bytes()),
                    f"Selected feature differs from frozen source: {identifier}")
            continuity = row.get("continuity")
            if continuity is not None:
                prior = selected_by_id.get(continuity["from"])
                require(prior is not None and ref_key(continuity["basis_claim"]) in claims,
                        f"Continuity lacks selected prior finding or basis: {identifier}")
                basis = claims[ref_key(continuity["basis_claim"])]["claim"]
                require(basis.get("subject") == "e-" + row["subject"] and
                        basis.get("predicate") == "feature-support" and
                        basis.get("scope") == continuity_scope(row, prior) and
                        basis.get("value") == continuity_value(row, prior) and
                        basis.get("polarity") == claim["polarity"],
                        f"Continuity basis does not assert the exact forward edition relationship: {identifier}")
                premises = {ref_key(edge["basis"]) for edge in item["dependencies"]
                            if edge["relation"] == "premise" and edge["basis"]["kind"] == "claim"}
                require({ref_key(prior["claim"]), ref_key(continuity["basis_claim"])} <= premises,
                        f"Continuity lacks direct SCES premise dependencies: {identifier}")
            current = row["feature"]
            while current is not None:
                term = self.ontology.terms["features"][current]
                term_name = f"ontology/v1/features/{current}.json"
                require(frozen_terms.get(term_name) == git_blob_id((self.root / term_name).read_bytes()),
                        f"Selected feature term differs from frozen source: {current}")
                used_terms.add(current)
                current = term.get("parent")
            used_planes.add(row["plane"])
            selected.append(row)
        return selected, used_terms, used_planes

    def project(self, report, claims):
        """Map a release already qualified by the pinned SCES validator."""
        if not any(ref_key(row["claim"]) in claims for row in self.findings.values()):
            return {"schema": VERSION, "ontology_version": "ontology-v1",
                    "status": "provisional-no-selected-feature-claims",
                    "feature_terms": [], "planes": [], "selected_feature_findings": [],
                    "provisional_feature_findings": len(self.findings)}
        selected, terms, planes = self.selected(report, claims)
        return {"schema": VERSION, "ontology_version": "ontology-v1",
                "status": "selected-claims-projected",
                "release": report["release"], "source_commit": report["source_commit"],
                "feature_terms": [self.ontology.terms["features"][key] for key in sorted(terms)],
                "planes": [self.ontology.planes[key] for key in sorted(planes)],
                "selected_feature_findings": selected,
                "provisional_feature_findings": len(self.findings) - len(selected)}

    def export(self, policy):
        if self.index is None:
            self.index = Index(self.root)
        report, claims = self.index.qualified(policy)
        require(report is not None, "No qualified release is selected")
        projected = self.project(report, claims)
        require(projected["status"] == "selected-claims-projected",
                "No selected feature claims; canonical feature build is unavailable")
        return projected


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
        registry = FeatureRegistry(args.root)
        if args.command == "validate":
            output = {"valid": True, "schema": VERSION, "findings": len(registry.findings)}
        else:
            require(args.policy is not None, "A qualified export requires --policy")
            target = args.output.resolve()
            directory = registry.root / "build"
            require(directory.resolve() == directory and target != directory and
                    target.is_relative_to(directory), "Write generated features below build/")
            blob = encode(registry.export(args.policy))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
            output = {"output": str(target), "sha256": sha256(blob).hexdigest()}
        sys.stdout.buffer.write(encode(output))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index features: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
