"""Read-only v1 research-obligation ledger and gap analysis.

The ledger measures investigations, not language capability. A missing assessment is
unperformed in this ledger; an old claim or candidate disposition is reported as
legacy work until it is mapped to an explicit obligation. Terminal assessments do
not by themselves make an assertion SCES-qualified or published.
"""

import argparse
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from index import Index
from ontology import Ontology


VERSION = "obligation-v1"
ID = re.compile(r"[0-9a-f]{32}")
SLUG = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*")
CLAIM_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
HEX = re.compile(r"[0-9a-f]{64}")
LANGUAGE_KINDS = {"language", "dialect", "edition"}
TERMINAL = {"established", "inapplicable", "disputed", "unavailable"}
STATUSES = TERMINAL | {"investigating"}
SEARCH_OUTCOMES = {"inspected", "inaccessible", "no-relevant-evidence", "contrary-evidence"}

# Each item is a research question. Answering a question requires scoped evidence;
# its presence here does not assert that a feature or use exists.
COMMON_PROFILES = (
    "identity", "classification", "origin", "creators", "originating-organizations",
    "historical-motivation", "history", "edition-evolution", "design-philosophy",
    "semantics", "paradigms", "computational-model", "implementations",
    "platforms", "practical-use", "commercial-implementation",
    "commercial-utilization", "adoption", "ecosystem", "interoperability",
    "governance", "licensing", "lifecycle", "lineage",
)
FAMILY_PROFILES = (
    "identity", "classification", "origin", "creators", "history",
    "design-philosophy", "governance", "lifecycle", "lineage",
)
IMPLEMENTATION_PROFILES = (
    "identity", "classification", "origin", "history", "platforms",
    "interoperability", "licensing", "lifecycle", "lineage",
)
PROFILE_BY_KIND = {
    "language": COMMON_PROFILES,
    "dialect": COMMON_PROFILES,
    "edition": COMMON_PROFILES,
    "family": FAMILY_PROFILES,
    "implementation": IMPLEMENTATION_PROFILES,
}
# A profile is a question about a specific kind of fact, not a free-form
# `scope.dimension` label that any otherwise supported claim can borrow.
# This structural table does not establish the fact or replace SCES review.
PROFILE_PREDICATES = {
    "identity": {"identity-boundary"},
    "classification": {"identity-boundary"},
    "origin": {"language-history"},
    "creators": {"language-history"},
    "originating-organizations": {"language-history"},
    "historical-motivation": {"language-history", "language-design"},
    "history": {"language-history"},
    "edition-evolution": {"language-history"},
    "design-philosophy": {"language-design"},
    "semantics": {"normative-semantics", "implementation-behavior"},
    "paradigms": {"language-design"},
    "computational-model": {"language-design", "normative-semantics"},
    "implementations": {"implementation-behavior", "commercial-implementation"},
    "platforms": {"implementation-behavior"},
    "practical-use": {"documented-application", "commercial-utilization"},
    "commercial-implementation": {"commercial-implementation"},
    "commercial-utilization": {"commercial-utilization"},
    "adoption": {"empirical-observation"},
    "ecosystem": {"ecosystem-support"},
    "interoperability": {"compatibility", "cross-index-relationship"},
    "governance": {"language-history"},
    "licensing": {"language-history"},
    "lifecycle": {"language-history", "implementation-behavior"},
    "lineage": {"language-history"},
}
if set(PROFILE_PREDICATES) != set().union(*PROFILE_BY_KIND.values()):
    raise RuntimeError("Every profile needs an explicit predicate contract")
LEGACY_PREDICATE_HINTS = {
    "language-history": "history",
    "language-design": "design-philosophy",
    "normative-semantics": "semantics",
    "implementation-behavior": "implementations",
    "compatibility": "interoperability",
}


class ObligationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ObligationError(message)


def nonblank(value):
    return type(value) is str and bool(value.strip())


def ref_key(ref):
    return ref["id"], ref["revision"]


def scope_token(identifier):
    """Map ontology/obligation IDs to SCES scope values without losing identity."""
    return identifier.replace("-", "_")


def valid_claim_ref(ref):
    return (type(ref) is dict and set(ref) == {"kind", "id", "revision"} and
            ref["kind"] == "claim" and type(ref["id"]) is str and
            CLAIM_ID.fullmatch(ref["id"]) is not None and
            type(ref["revision"]) is int and ref["revision"] > 0)


def exact_date(value):
    require(type(value) is str and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value),
            f"Expected ISO calendar date: {value}")
    date.fromisoformat(value)
    return value


def obligation_path(root, key):
    digest = sha256(key.encode("utf-8")).hexdigest()
    return root / "research" / "obligations" / "v1" / digest[:2] / f"{digest}.json"


def expected_obligations(index, ontology):
    """Yield deterministic (key, family) pairs, without inferring applicability."""
    for identifier in sorted(index.candidates):
        yield f"candidate:{identifier}:adjudication", "candidate"
    feature_terms = ontology.terms["features"]
    for identifier, entity in sorted(index.entities.items()):
        kind = entity["kind"]
        for profile in PROFILE_BY_KIND[kind]:
            yield f"entity:{identifier}:profile:{profile}", "profile"
        if kind not in LANGUAGE_KINDS:
            continue
        for term_id, term in sorted(feature_terms.items()):
            for plane in sorted(term["planes"]):
                yield f"entity:{identifier}:feature:{term_id}:{plane}", "feature"
        for plural, family in (("applications", "application"),
                               ("industries", "industry"), ("metrics", "metric")):
            for term_id in sorted(ontology.terms[plural]):
                yield f"entity:{identifier}:{family}:{term_id}", family


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON key {key} in {path}")
            result[key] = value
        return result
    return json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda value: require(False, f"Invalid number {value}"))


class Ledger:
    def __init__(self, root, *, index=None, ontology=None):
        self.root = Path(root).resolve()
        self.index = index if index is not None else Index(self.root)
        self.ontology = ontology if ontology is not None else Ontology(self.root)
        self.expected = dict(expected_obligations(self.index, self.ontology))
        self.selection = self._selection()
        self.dispositions = self._current_dispositions()
        self.assessments = self._load_assessments()
        self.legacy = self._legacy_hints()

    def _selection(self):
        path = self.root / "sces" / "publication.json"
        if not path.is_file():
            return set()
        row = read_json(path)
        require(type(row) is dict and type(row.get("claims")) is list,
                "Invalid active publication selection")
        refs = row["claims"]
        require(all(valid_claim_ref(ref) for ref in refs), "Invalid selected claim reference")
        return {ref_key(ref) for ref in refs}

    def _current_dispositions(self):
        """Resolve the latest immutable SCES event for each exact claim revision."""
        folder = self.root / "sces" / "records" / "disposition"
        if not folder.exists():
            return {}
        require(folder.is_dir() and folder.resolve() == folder,
                "Linked SCES disposition directory")
        events = defaultdict(list)
        for path in sorted(folder.iterdir()):
            require(path.is_file() and path.resolve() == path and path.suffix == ".json",
                    f"Unexpected SCES disposition path: {path}")
            event = read_json(path)
            require(type(event) is dict and event.get("kind") == "disposition" and
                    nonblank(event.get("id")) and CLAIM_ID.fullmatch(event["id"]) and
                    type(event.get("revision")) is int and event["revision"] > 0 and
                    path.name == f"{event['id']}--{event['revision']}.json",
                    f"Invalid SCES disposition identity: {path}")
            target = event.get("target")
            require(valid_claim_ref(target) or
                    (type(target) is dict and set(target) == {"kind", "id", "revision"} and
                     target["kind"] == "source" and nonblank(target["id"]) and
                     type(target["revision"]) is int and target["revision"] > 0),
                    f"Invalid SCES disposition target: {path}")
            if target["kind"] == "claim":
                events[ref_key(target)].append(event)
        current = {}
        for target, history in events.items():
            previous = None
            for event in sorted(history, key=lambda item: item["revision"]):
                if previous is None:
                    require(event["revision"] == 1 and "replaces" not in event,
                            f"Invalid initial SCES disposition: {target}")
                else:
                    require(event["id"] == previous["id"] and
                            event["revision"] == previous["revision"] + 1 and
                            event.get("replaces") == {"kind": "disposition", "id": previous["id"],
                                                      "revision": previous["revision"]},
                            f"Broken SCES disposition chain: {target}")
                previous = event
            current[target] = previous
        return current

    def _load_assessments(self):
        folder = self.root / "research" / "obligations" / "v1"
        if not folder.exists():
            return {}
        require(folder.is_dir() and folder.resolve() == folder, "Linked obligation directory")
        found = {}
        for path in sorted(folder.rglob("*")):
            require(path.resolve() == path, f"Linked obligation path: {path}")
            if path.is_dir():
                continue
            require(path.suffix == ".json", f"Unexpected obligation file: {path}")
            row = read_json(path)
            self.validate_assessment(row, path)
            key = row["key"]
            require(path == obligation_path(self.root, key), f"Misplaced obligation file: {path}")
            require(key not in found, f"Duplicate obligation: {key}")
            found[key] = row
        return found

    def _safe_artifact(self, path_text, digest):
        require(type(path_text) is str and nonblank(path_text) and
                "\\" not in path_text and re.fullmatch(r"[0-9a-f]{64}", digest or ""),
                "Invalid review artifact reference")
        relative = PurePosixPath(path_text)
        require(not relative.is_absolute() and ".." not in relative.parts and
                relative.parts[0] in {"research", "sces"}, "Review artifact must be repository-local")
        path = self.root.joinpath(*relative.parts)
        require(path.is_file() and path.resolve() == path, f"Missing or linked review artifact: {path_text}")
        require(sha256(path.read_bytes()).hexdigest() == digest,
                f"Review artifact digest differs: {path_text}")

    def _claim_matches_question(self, key, claim):
        parts = key.split(":")
        scope = claim.get("scope", {})
        predicate = claim.get("predicate")
        family = parts[2]
        if family == "feature":
            return (predicate == "feature-support" and
                    scope.get("feature") == scope_token(parts[3]) and
                    scope.get("plane") == scope_token(parts[4]) and
                    nonblank(scope.get("support")))
        if family == "application":
            return (predicate == "documented-application" and
                    scope.get("application") == scope_token(parts[3]))
        if family == "industry":
            return (predicate == "commercial-utilization" and
                    scope.get("industry") == scope_token(parts[3]))
        if family == "metric":
            return (predicate == "empirical-observation" and
                    scope.get("metric") == scope_token(parts[3]))
        if family == "profile":
            if parts[3] == "identity":
                return predicate == "identity-boundary"
            return (predicate in PROFILE_PREDICATES[parts[3]] and
                    scope.get("dimension") == scope_token(parts[3]))
        return True

    def validate_assessment(self, row, path=None):
        where = str(path) if path else "assessment"
        required = {"version", "key", "status", "summary", "claims", "search", "review", "reconsider_on"}
        require(type(row) is dict and set(row) == required and row["version"] == VERSION and
                nonblank(row["key"]) and row["key"] in self.expected and
                row["status"] in STATUSES and nonblank(row["summary"]) and
                type(row["claims"]) is list and type(row["search"]) is list and
                type(row["reconsider_on"]) is list and
                all(nonblank(item) for item in row["reconsider_on"]),
                f"Invalid obligation assessment: {where}")
        claims = row["claims"]
        require(all(valid_claim_ref(ref) for ref in claims) and
                len({ref_key(ref) for ref in claims}) == len(claims),
                f"Invalid or duplicate claim reference: {where}")
        if row["status"] in {"established", "inapplicable"}:
            require(claims, f"{row['status']} requires exact claim references: {where}")
        subject_kind, subject_id, *_ = row["key"].split(":")
        matched_question = False
        for ref in claims:
            claim_path = self.root / "sces" / "records" / "claim" / f"{ref['id']}--{ref['revision']}.json"
            require(claim_path.is_file() and claim_path.resolve() == claim_path,
                    f"Missing exact claim {ref_key(ref)}: {where}")
            claim = read_json(claim_path)
            require(all(claim.get(field) == value for field, value in ref.items()),
                    f"Misidentified exact claim {ref_key(ref)}: {where}")
            if row["status"] in {"established", "inapplicable"}:
                disposition = self.dispositions.get(ref_key(ref))
                require(disposition is not None and
                        disposition.get("evidence") == "supported" and
                        disposition.get("verification") == "independently-reviewed",
                        f"Current SCES disposition is not supported and independently reviewed: {where}")
            if subject_kind == "entity":
                require(claim.get("subject") == "e-" + subject_id,
                        f"Claim belongs to another entity: {where}")
                match = self._claim_matches_question(row["key"], claim)
                if row["key"].endswith(":profile:identity"):
                    match &= ref == self.index.entities[subject_id]["identity_claim"]
                if row["status"] == "inapplicable":
                    match = (claim.get("predicate") == "investigation-outcome" and
                             claim.get("scope", {}).get("dimension") == scope_token(row["key"]))
                matched_question |= match
            else:
                candidate = self.index.candidates[subject_id]
                require(ref in candidate.get("evidence", []),
                        f"Claim is not linked to candidate evidence: {where}")
                if row["status"] == "established":
                    require(candidate["disposition"] != "unresolved",
                            f"Unresolved candidate cannot have established adjudication: {where}")
                    expected_subjects = {"c-" + subject_id}
                    if "entity" in candidate:
                        expected_subjects.add("e-" + candidate["entity"])
                    matched_question |= (claim.get("predicate") == "identity-boundary" and
                                         claim.get("subject") in expected_subjects)
                elif row["status"] == "inapplicable":
                    require(False, f"Candidate adjudication cannot be inapplicable: {where}")
        if row["status"] in {"established", "inapplicable"}:
            require(matched_question, f"No exact claim maps to obligation question: {where}")
        searches = row["search"]
        for item in searches:
            require(type(item) is dict and set(item) ==
                    {"execution", "date", "locator", "outcome", "note",
                     "artifact", "artifact_sha256"} and
                    all(nonblank(item[field]) for field in
                        ("execution", "locator", "note", "artifact")) and
                    item["outcome"] in SEARCH_OUTCOMES,
                    f"Invalid search evidence: {where}")
            exact_date(item["date"])
            self._safe_artifact(item["artifact"], item["artifact_sha256"])
        review = row["review"]
        if row["status"] in TERMINAL:
            require(searches,
                    f"Terminal assessment needs retained search evidence: {where}")
            require(review is not None,
                    f"Terminal assessment needs independent review evidence: {where}")
        if row["status"] in {"disputed", "unavailable"}:
            require(row["reconsider_on"],
                    f"Terminal uncertainty needs reconsideration criteria: {where}")
        if review is not None:
            require(type(review) is dict and set(review) ==
                    {"execution", "date", "assessment", "artifact", "artifact_sha256"} and
                    all(nonblank(review[field]) for field in
                        ("execution", "assessment", "artifact")),
                    f"Invalid independent review evidence: {where}")
            exact_date(review["date"])
            if searches:
                require(review["execution"] not in {event["execution"] for event in searches} and
                        review["date"] >= max(event["date"] for event in searches),
                        f"Review must follow a distinct research execution: {where}")
            self._safe_artifact(review["artifact"], review["artifact_sha256"])
        if row["status"] == "investigating":
            require(searches or claims, f"Investigation needs recorded work: {where}")
        return True

    def _legacy_hints(self):
        hints = defaultdict(set)
        for identifier, row in self.index.candidates.items():
            if row["disposition"] != "unresolved" or row.get("evidence"):
                hints[f"candidate:{identifier}:adjudication"].add("candidate-ledger")
        for identifier, row in self.index.entities.items():
            hints[f"entity:{identifier}:profile:identity"].add("entity-identity-claim")
            if row["relations"]:
                key = f"entity:{identifier}:profile:lineage"
                if key in self.expected:
                    hints[key].add("entity-relations")
        claim_folder = self.root / "sces" / "records" / "claim"
        for path in claim_folder.glob("*.json"):
            claim = read_json(path)
            subject = claim.get("subject", "")
            profile = LEGACY_PREDICATE_HINTS.get(claim.get("predicate"))
            if profile and subject.startswith("e-"):
                key = f"entity:{subject[2:]}:profile:{profile}"
                if key in self.expected:
                    hints[key].add("unmapped-sces-claim")
        return hints

    def status(self, key):
        if key in self.assessments:
            return self.assessments[key]["status"]
        if key in self.legacy:
            return "legacy-work"
        return "unperformed"

    def coverage(self):
        by_family = defaultdict(Counter)
        totals = Counter()
        selected_assessments = 0
        for key, family in self.expected.items():
            state = self.status(key)
            by_family[family][state] += 1
            totals[state] += 1
            row = self.assessments.get(key)
            if row and row["claims"] and all(ref_key(ref) in self.selection for ref in row["claims"]):
                selected_assessments += 1
        return {
            "version": VERSION,
            "scope": "structural research-obligation ledger; selection membership is not SCES validation",
            "ontology_version": "ontology-v1",
            "discovery_cutoff": (self.index.discovery or {}).get("cutoff"),
            "denominators": {
                "candidates": len(self.index.candidates),
                "entities_by_kind": dict(sorted(Counter(row["kind"] for row in
                                                     self.index.entities.values()).items())),
                "ontology_terms": {kind: len(rows) for kind, rows in sorted(self.ontology.terms.items())},
                "feature_assessment_planes": len(self.ontology.planes),
                "expected_obligations": len(self.expected),
            },
            "statuses": dict(sorted(totals.items())),
            "by_family": {family: dict(sorted(counts.items())) for family, counts in sorted(by_family.items())},
            "explicit_assessments": len(self.assessments),
            "explicit_assessments_with_all_claims_in_active_selection": selected_assessments,
            "legacy_work_unmapped_to_explicit_assessments": sum(
                key not in self.assessments for key in self.legacy),
        }

    def list_rows(self, *, status=None, family=None, offset=0, limit=100):
        require(type(offset) is int and offset >= 0 and type(limit) is int and 0 < limit <= 1000,
                "Offset must be nonnegative and limit must be 1..1000")
        rows = []
        matched = 0
        for key, group in self.expected.items():
            state = self.status(key)
            if status and state != status or family and group != family:
                continue
            if matched >= offset and len(rows) < limit:
                assessment = self.assessments.get(key)
                rows.append({"key": key, "family": group, "status": state,
                             "legacy_hints": sorted(self.legacy.get(key, ())),
                             "claims": assessment["claims"] if assessment else []})
            matched += 1
        return {"total": matched, "offset": offset, "limit": limit, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate")
    commands.add_parser("coverage")
    listing = commands.add_parser("list")
    listing.add_argument("--status", choices=sorted(STATUSES | {"legacy-work", "unperformed"}))
    listing.add_argument("--family", choices=("candidate", "profile", "feature", "application",
                                              "industry", "metric"))
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    try:
        ledger = Ledger(args.root)
        if args.command == "coverage":
            result = ledger.coverage()
        elif args.command == "list":
            result = ledger.list_rows(status=args.status, family=args.family,
                                      offset=args.offset, limit=args.limit)
        else:
            result = {"valid": True, "version": VERSION,
                      "expected_obligations": len(ledger.expected),
                      "explicit_assessments": len(ledger.assessments)}
        print(json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index obligations: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
