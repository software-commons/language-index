"""Read-only shape validation for a proposed scoped research inventory.

This is deliberately not an Atlas projection, SCES qualification, or final-v1
publication gate. It checks a bounded declaration against the current source
tree, while a later scientific review must challenge its source roster.
"""

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys

from jsonschema import Draft202012Validator, FormatChecker

from index import Index
from obligations import Ledger, expected_obligations, read_json, scope_token
from ontology import Ontology
from observations import ObservationRegistry, claim_value as observation_claim_value
from features import FeatureRegistry, claim_value as feature_claim_value, expected_scope as feature_scope


VERSION = "scoped-coverage-v1"
BASE = PurePosixPath("research/coverage/v1")
ID = re.compile(r"[0-9a-f]{32}")
TERMINAL = {"established", "inapplicable", "disputed-after-search",
            "unavailable-after-search"}
SUPPORTED = {"metric", "feature", "history", "implementation"}


class CoverageError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise CoverageError(message)


def canonical_hash(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")
    return sha256(data).hexdigest()


def exact_date(value):
    require(type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
            f"Invalid ISO date: {value}")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise CoverageError(f"Invalid ISO date: {value}") from error


def exact_timestamp(value):
    require(type(value) is str and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]+)?Z", value),
        f"Invalid UTC execution timestamp: {value}")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise CoverageError(f"Invalid UTC execution timestamp: {value}") from error


def family_of(key):
    parts = key.split(":")
    if len(parts) == 4 and parts[0] == "entity" and ID.fullmatch(parts[1]):
        if parts[2] == "metric":
            return "metric"
        if parts[2] == "profile" and parts[3] in {"history", "implementations"}:
            return "history" if parts[3] == "history" else "implementation"
    if len(parts) == 5 and parts[0] == "entity" and ID.fullmatch(parts[1]) and parts[2] == "feature":
        return "feature"
    return None


def partition_path(identifier):
    return (BASE / "partitions" / identifier[:2] / f"{identifier}.json").as_posix()


def frame_path(identifier):
    return (BASE / "frames" / f"{identifier}.json").as_posix()


class ScopedCoverage:
    def __init__(self, root, *, index=None, ontology=None):
        self.root = Path(root).resolve()
        self.index = index if index is not None else Index(self.root)
        self.ontology = ontology if ontology is not None else Ontology(self.root)
        schema_path = self.root / "schemas/domain/scoped-coverage-v1.schema.json"
        require(schema_path.is_file() and schema_path.resolve() == schema_path,
                "Missing or linked scoped-coverage schema")
        schema = read_json(schema_path)
        Draft202012Validator.check_schema(schema)
        self.schema = Draft202012Validator(schema, format_checker=FormatChecker())
        self.expected = dict(expected_obligations(self.index, self.ontology))
        self.cutoff = None
        self.observations = None
        self.features = None

    def _safe_path(self, path_text, *, prefixes=("research/",)):
        require(type(path_text) is str and "\\" not in path_text and
                any(path_text.startswith(prefix) for prefix in prefixes),
                f"Invalid repository path: {path_text}")
        relative = PurePosixPath(path_text)
        require(not relative.is_absolute() and all(part not in {"", ".", ".."} for part in relative.parts)
                and relative.as_posix() == path_text, f"Noncanonical repository path: {path_text}")
        path = self.root.joinpath(*relative.parts)
        require(path.is_file() and path.resolve() == path,
                f"Missing or linked repository file: {path_text}")
        return path

    def _load(self, path_text):
        path = self._safe_path(path_text)
        row = read_json(path)
        errors = sorted(self.schema.iter_errors(row), key=lambda error: str(error.path))
        require(not errors, f"Scoped coverage schema rejected {path_text}: "
                f"{errors[0].message if errors else ''}")
        return row

    def _artifact(self, ref):
        path = self._safe_path(ref["path"], prefixes=("research/", "sces/artifacts/"))
        require(sha256(path.read_bytes()).hexdigest() == ref["sha256"],
                f"Artifact digest differs: {ref['path']}")

    def _evidence(self, pair, where):
        search, review = pair["search"], pair["review"]
        require(exact_timestamp(search["timestamp"]) < exact_timestamp(review["timestamp"])
                and search["execution"] != review["execution"],
                f"Review must be a distinct later execution: {where}")
        artifacts = [search["artifact"], search["receipt"], review["artifact"], review["receipt"]]
        require(len({item["path"] for item in artifacts}) == 4 and
                search["artifact"]["sha256"] != review["artifact"]["sha256"],
                f"Search and review artifacts/receipts must be distinct: {where}")
        for item in artifacts:
            self._artifact(item)

    def _source(self, ref):
        path = f"sces/records/source/{ref['id']}--{ref['revision']}.json"
        source_path = self.root / path
        require(source_path.is_file() and source_path.resolve() == source_path,
                f"Missing exact source: {path}")
        row = read_json(source_path)
        require(all(row.get(field) == value for field, value in ref.items()),
                f"Misidentified exact source: {path}")
        return row

    def _known_editions(self, subject):
        entity = self.index.entities[subject]
        if entity["kind"] == "edition":
            return {subject}
        children = {identifier for identifier, row in self.index.entities.items()
                    if row["kind"] == "edition" and any(
                        relation["type"] == "edition-of" and
                        relation["target"] == {"id": subject}
                        for relation in row["relations"])}
        return children or {"unversioned"}

    def _known_targets(self, subject):
        entity = self.index.entities[subject]
        return {relation["target"]["id"] for relation in entity["relations"]
                if relation["type"] == "implemented-by" and
                "index" not in relation["target"]}

    def _frame(self, row, path_text):
        require(row["record_type"] == "frame" and path_text == frame_path(row["id"]),
                f"Misplaced source frame: {path_text}")
        subject = row["subject"]
        require(subject in self.index.entities and row["edition"] in self._known_editions(subject),
                f"Frame has unknown subject or unreviewed edition boundary: {row['id']}")
        require(row["details"]["kind"] == row["family"],
                f"Source frame details differ from family: {row['id']}")
        source = self._source(row["source_ref"])
        require(source.get("publisher") == row["publisher"] and
                source.get("release") == row["source_revision"],
                f"Source frame publisher or revision differs from exact source: {row['id']}")
        start, end = exact_date(row["span"]["start"]), exact_date(row["span"]["end"])
        require(start <= end <= self.cutoff, f"Source frame span exceeds research cutoff: {row['id']}")
        waves = sorted((exact_date(item["start"]), exact_date(item["end"]))
                       for item in row["known_missing_waves"])
        for i, (wave_start, wave_end) in enumerate(waves):
            require(start <= wave_start <= wave_end <= end and
                    (i == 0 or waves[i - 1][1] < wave_start),
                    f"Invalid or overlapping missing waves: {row['id']}")
        if row["family"] == "metric":
            require(row["details"]["metric"] in self.ontology.terms["metrics"],
                    f"Unknown metric in source frame: {row['id']}")
        if row["family"] == "implementation":
            target = row["details"]["target"]
            require(target == "population" or target in self._known_targets(subject) or
                    re.fullmatch(r"provisional:[a-z][a-z0-9-]*", target),
                    f"Unbound implementation target: {row['id']}")
        self._evidence(row["decision"], f"frame {row['id']}")

    def _scope(self, row, frame):
        key, scope = row["key"], row["scope"]
        family = family_of(key)
        require(family in SUPPORTED and key in self.expected,
                f"Unsupported or unexpected scoped obligation: {key}")
        subject = key.split(":")[1]
        require(frame["family"] == family and frame["subject"] == subject and
                frame["edition"] == scope.get("edition") and frame["id"] == scope.get("frame"),
                f"Partition frame, subject, or edition differs: {key}")
        if family == "metric":
            fields = {"frame", "edition", "counted_unit", "population", "geography",
                      "industry", "method_revision", "observation_class"}
            details = frame["details"]
            require(all(scope.get(name) == details[name] for name in fields - {"frame", "edition"})
                    and details["metric"] == key.split(":")[3],
                    f"Metric frame or denominator/method differs: {key}")
        elif family == "feature":
            fields = {"frame", "edition", "feature", "plane"}
            require(scope.get("feature") == key.split(":")[3] and
                    scope.get("plane") == key.split(":")[4],
                    f"Feature term or plane differs: {key}")
        elif family == "history":
            fields = {"frame", "edition"}
        else:
            fields = {"frame", "edition", "target", "channel"}
            require(scope.get("target") == frame["details"]["target"] and
                    scope.get("channel") in {"implementation", "commercial-implementation"},
                    f"Implementation target or channel differs: {key}")
        require(set(scope) == fields, f"Irrelevant or missing scope fields: {key}")
        return family

    def _claim(self, ref, row, cell, frame, ledger):
        claim_path = self.root / "sces" / "records" / "claim" / f"{ref['id']}--{ref['revision']}.json"
        require(claim_path.is_file() and claim_path.resolve() == claim_path,
                f"Missing exact selected claim: {ref['id']}--{ref['revision']}")
        claim = read_json(claim_path)
        require(all(claim.get(field) == value for field, value in ref.items()) and
                (ref["id"], ref["revision"]) in ledger.selection,
                f"Claim is unselected or misidentified: {ref['id']}--{ref['revision']}")
        disposition = ledger.dispositions.get((ref["id"], ref["revision"]))
        require(disposition is not None and disposition.get("evidence") == "supported" and
                disposition.get("verification") == "independently-reviewed",
                f"Claim lacks current independent SCES support: {ref['id']}--{ref['revision']}")
        key, scope = row["key"], row["scope"]
        claim_scope = claim.get("scope", {})
        require(claim.get("subject") == "e-" + key.split(":")[1] and
                claim_scope.get("source-frame") == scope_token(frame["id"]),
                f"Claim subject or source frame differs: {ref['id']}")
        family = family_of(key)
        if family == "metric":
            if self.observations is None:
                self.observations = ObservationRegistry(self.root)
            matches = [item for item in self.observations.observations.values()
                       if item["claim"] == ref]
            require(len(matches) == 1, f"Metric claim needs one exact domain observation: {ref['id']}")
            observation = matches[0]
            method = self.observations.methods[(observation["method"]["id"],
                                                observation["method"]["revision"])]
            expected_scope = self.observations.observation_scope(observation, method)
            matched = (claim.get("predicate") == "empirical-observation" and
                       claim.get("value") == observation_claim_value(observation) and
                       claim_scope == expected_scope and
                       observation["subject"] == key.split(":")[1] and
                       observation["metric"] == key.split(":")[3] and
                       observation["period"]["start"] == cell["start"] and
                       observation["period"]["end"] == cell["end"] and
                       observation.get("edition", "unversioned") == scope["edition"] and
                       observation["unit"] == scope["counted_unit"] and
                       observation["population"] == scope["population"] and
                       observation["geography"] == scope["geography"] and
                       observation.get("industry", "all") == scope["industry"] and
                       observation["observation_class"] == scope["observation_class"] and
                       expected_scope["method"] == scope["method_revision"] and
                       frame["source_ref"] in observation["source_refs"] and
                       frame["source_ref"] in method["source_refs"])
        elif family == "feature":
            if self.features is None:
                self.features = FeatureRegistry(self.root)
            matches = [item for item in self.features.findings.values() if item["claim"] == ref]
            require(len(matches) == 1, f"Feature claim needs one exact domain finding: {ref['id']}")
            finding = matches[0]
            period = cell["start"].replace("-", ".") + ":" + cell["end"].replace("-", ".")
            matched = (claim.get("predicate") == "feature-support" and
                       claim.get("value") == feature_claim_value(finding) and
                       claim_scope == feature_scope(finding) and
                       finding["subject"] == key.split(":")[1] and
                       finding["edition"] == scope["edition"] and
                       finding["feature"] == scope["feature"] and
                       finding["plane"] == scope["plane"] and
                       frame["source_ref"] in finding["source_refs"] and
                       finding["scope"].get("source-frame") == scope_token(frame["id"]) and
                       finding["scope"].get("period") == period)
        elif family == "history":
            period = cell["start"].replace("-", ".") + ":" + cell["end"].replace("-", ".")
            matched = (claim.get("predicate") == "language-history" and
                       claim_scope.get("dimension") == "history" and
                       claim_scope.get("period") == period and
                       claim_scope.get("edition", "unversioned") == scope["edition"])
        else:
            period = cell["start"].replace("-", ".") + ":" + cell["end"].replace("-", ".")
            matched = (claim.get("predicate") in {"implementation-behavior",
                                                  "commercial-implementation"} and
                       claim_scope.get("dimension") == "implementations" and
                       claim_scope.get("implementation") == scope_token(scope["target"]) and
                       claim_scope.get("channel") == scope_token(scope["channel"]) and
                       claim_scope.get("period") == period and
                       claim_scope.get("edition", "unversioned") == scope["edition"])
        require(matched, f"Claim does not match scoped obligation: {ref['id']}")

    def _partition(self, row, path_text, frame, ledger):
        require(row["record_type"] == "partition" and
                row["id"] == canonical_hash({"key": row["key"], "scope": row["scope"]}) and
                path_text == partition_path(row["id"]),
                f"Noncanonical partition ID/path: {path_text}")
        self._scope(row, frame)
        start, end = exact_date(row["start"]), exact_date(row["end"])
        require(start <= exact_date(frame["span"]["start"]) and end == self.cutoff,
                f"Partition does not cover earliest frame boundary through research cutoff: {row['key']}")
        self._evidence(row["start_basis"]["evidence"], f"start basis {row['id']}")
        previous = None
        counts = Counter()
        for cell in row["cells"]:
            first, last = exact_date(cell["start"]), exact_date(cell["end"])
            require(first <= last and (first == start if previous is None else
                                        first == previous + timedelta(days=1)),
                    f"Missing, overlapping, or unordered cell interval: {row['key']}")
            require(cell["id"] == canonical_hash({"partition": row["id"],
                                                  "start": cell["start"], "end": cell["end"]}),
                    f"Noncanonical scoped cell ID: {row['key']}")
            outcome = cell["outcome"]
            if outcome in TERMINAL:
                require(cell["evidence"] is not None, f"Terminal cell lacks evidence: {cell['id']}")
                self._evidence(cell["evidence"], f"cell {cell['id']}")
            elif cell["evidence"] is not None:
                self._evidence(cell["evidence"], f"open cell {cell['id']}")
            if outcome == "established":
                require(first >= exact_date(frame["span"]["start"]) and
                        last <= exact_date(frame["span"]["end"]),
                        f"Established cell exceeds source frame span: {cell['id']}")
                require(all(last < exact_date(wave["start"]) or
                            first > exact_date(wave["end"])
                            for wave in frame["known_missing_waves"]),
                        f"Established cell crosses a known missing wave: {cell['id']}")
                for ref in cell["claims"]:
                    self._claim(ref, row, cell, frame, ledger)
            else:
                require(not cell["claims"], f"Non-established cell cannot assert claims: {cell['id']}")
            if outcome in {"disputed-after-search", "unavailable-after-search"}:
                require(cell["reconsider_on"], f"Uncertainty needs reconsideration trigger: {cell['id']}")
            counts[outcome] += 1
            previous = last
        require(previous == end, f"Cell partition stops before research cutoff: {row['key']}")
        return counts

    def validate(self):
        inventory_path = (BASE / "inventory.json").as_posix()
        inventory = self._load(inventory_path)
        require(inventory["record_type"] == "inventory", "Expected scoped inventory")
        self.cutoff = exact_date(inventory["research_cutoff"])
        discovery = (self.index.discovery or {}).get("cutoff")
        require(discovery is not None and inventory["discovery_cutoff"] == discovery and
                exact_date(discovery) < self.cutoff,
                "Research cutoff must be separately declared after the exact discovery cutoff")
        for field, expected in (("entities", sorted(self.index.entities)),
                                ("candidates", sorted(self.index.candidates)),
                                ("expected_obligations", sorted(self.expected))):
            require(inventory[field] == expected, f"Inventory {field} differs from frozen structural census")
        frame_paths, partition_paths = inventory["frames"], inventory["partitions"]
        require(frame_paths == sorted(set(frame_paths)) and
                partition_paths == sorted(set(partition_paths)),
                "Frame and partition paths must be unique and sorted")
        for folder, listed in (("frames", frame_paths), ("partitions", partition_paths)):
            directory = self.root.joinpath(*(BASE / folder).parts)
            actual = sorted(path.relative_to(self.root).as_posix() for path in directory.rglob("*")
                            if path.is_file()) if directory.exists() else []
            require(actual == listed, f"Unlisted or missing {folder} files")
        frames = {}
        for path_text in frame_paths:
            row = self._load(path_text)
            self._frame(row, path_text)
            require(row["id"] not in frames, f"Duplicate source frame ID: {row['id']}")
            frames[row["id"]] = row
        ledger = Ledger(self.root, index=self.index, ontology=self.ontology)
        counts = Counter()
        used = set()
        represented = defaultdict(set)
        for path_text in partition_paths:
            row = self._load(path_text)
            frame_id = row["scope"].get("frame")
            require(frame_id in frames, f"Unknown source frame in partition: {path_text}")
            signature = row["key"], frame_id
            require(signature not in represented[row["key"]], f"Duplicate scoped frame partition: {path_text}")
            represented[row["key"]].add(signature)
            used.add(frame_id)
            counts.update(self._partition(row, path_text, frames[frame_id], ledger))
        require(used == set(frames), "Every declared source frame needs a scoped partition")
        for key, signatures in represented.items():
            family = family_of(key)
            subject = key.split(":")[1]
            relevant = {identifier for identifier, frame in frames.items()
                        if frame["subject"] == subject and frame["family"] == family and
                        (family != "metric" or frame["details"]["metric"] == key.split(":")[3])}
            require({frame for _, frame in signatures} == relevant,
                    f"Scoped obligation omits a declared source frame: {key}")
            admitted = self._known_editions(subject)
            require({frames[frame]["edition"] for _, frame in signatures} == admitted,
                    f"Scoped obligation omits an admitted edition: {key}")
            if family == "implementation":
                targets = {frames[frame]["details"]["target"] for _, frame in signatures}
                require("population" in targets and self._known_targets(subject) <= targets,
                        f"Implementation roster lacks population search or known target: {key}")
        supported_expected = {key for key in self.expected if family_of(key) in SUPPORTED}
        missing_supported = supported_expected - set(represented)
        unsupported_expected = set(self.expected) - supported_expected
        open_cells = counts["investigating"] + counts["unperformed"]
        return {"valid_shape": True, "schema": VERSION,
                "expected_structural_obligations": len(self.expected),
                "represented_obligations": len(represented),
                "missing_supported_obligations": len(missing_supported),
                "unsupported_structural_obligations": len(unsupported_expected),
                "complete_shape": not missing_supported and not unsupported_expected and not open_cells,
                "source_frames": len(frames), "scoped_partitions": len(partition_paths),
                "cells_by_outcome": dict(sorted(counts.items())),
                "release_qualified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        result = ScopedCoverage(args.root).validate()
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index scoped coverage: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
