"""Guarded v2 shape check for reviewed epochs and feature source applicability.

This validates declarations and exact local receipts. It does not judge whether
the source roster is complete, independently verify a fact, or open publication.
"""

import argparse
from collections import Counter, defaultdict
from datetime import timedelta
import json
from pathlib import Path, PurePosixPath
import re
import sys

from jsonschema import Draft202012Validator, FormatChecker

from obligations import LANGUAGE_KINDS, Ledger, read_json
from scoped_coverage import (CoverageError, ScopedCoverage, SUPPORTED, TERMINAL,
                             canonical_hash, exact_date, family_of, require)


VERSION = "scoped-coverage-v2"
BASE = PurePosixPath("research/coverage/v2")


def epoch_path(subject):
    return (BASE / "epochs" / f"{subject}.json").as_posix()


def frame_path(identifier):
    return (BASE / "frames" / f"{identifier}.json").as_posix()


def partition_path(identifier):
    return (BASE / "partitions" / identifier[:2] / f"{identifier}.json").as_posix()


def applicability_path(identifier):
    return (BASE / "feature-applicability" / f"{identifier}.json").as_posix()


def assignment_path(subject, epoch):
    return (BASE / "feature-assignments" / subject / f"{epoch}.json").as_posix()


class ScopedCoverageV2(ScopedCoverage):
    def __init__(self, root, *, index=None, ontology=None):
        # Resolve the directory once. Read its contents at validation time,
        # including on the first call if the files changed after construction.
        self.root = Path(root).resolve()
        self._provided_index = index
        self._provided_ontology = ontology

    def _begin_run(self):
        """Rebuild the census, schemas and per-run state for this traversal."""
        super().__init__(self.root, index=self._provided_index, ontology=self._provided_ontology)
        schema_path = self.root / "schemas/domain/scoped-coverage-v2.schema.json"
        require(schema_path.is_file() and schema_path.resolve() == schema_path,
                "Missing or linked scoped-coverage v2 schema")
        schema = read_json(schema_path)
        Draft202012Validator.check_schema(schema)
        self.schema = Draft202012Validator(schema, format_checker=FormatChecker())
        self.epochs = {}
        self.subject_epochs = defaultdict(dict)
        self.applicability = {}
        self.assignments = {}
        self.provisional_epochs = 0
        self.open_assignments = 0

    def _epoch_roster(self, row, path_text):
        subject = row["subject"]
        require(row["record_type"] == "subject-epochs" and
                path_text == epoch_path(subject) and
                subject in self.index.entities and
                self.index.entities[subject]["kind"] in LANGUAGE_KINDS,
                f"Misplaced or unsupported subject-epoch roster: {path_text}")
        require(exact_date(row["research_cutoff"]) == self.cutoff,
                f"Epoch roster cutoff differs: {subject}")
        horizon = row["parent_horizon"]
        horizon_start = exact_date(horizon["start"])
        require(horizon_start <= self.cutoff, f"Parent horizon exceeds cutoff: {subject}")
        self._evidence(horizon["decision"], f"parent horizon {subject}")
        kind = self.index.entities[subject]["kind"]
        children = {identifier for identifier, entity in self.index.entities.items()
                    if entity["kind"] == "edition" and any(
                        relation["type"] == "edition-of" and
                        relation["target"] == {"id": subject}
                        for relation in entity["relations"])}
        expected = {subject} if kind == "edition" else {"unversioned"} | children
        require([item["edition"] for item in row["epochs"]] == sorted(expected),
                f"Epoch roster omits or duplicates an admitted edition: {subject}")
        for item in row["epochs"]:
            start, end = exact_date(item["start"]), exact_date(item["end"])
            require(horizon_start <= start <= end == self.cutoff,
                    f"Epoch window exceeds reviewed horizon or cutoff: {subject}")
            if item["edition"] in {"unversioned", subject}:
                require(start == horizon_start and
                        item["start_status"] == horizon["start_status"],
                        f"Base epoch differs from parent horizon: {subject}")
            require(item["id"] == canonical_hash({"subject": subject,
                                                   "edition": item["edition"],
                                                   "start": item["start"],
                                                   "end": item["end"]}),
                    f"Noncanonical epoch ID: {subject}")
            self._evidence(item["decision"], f"epoch {item['id']}")
            require(item["id"] not in self.epochs, f"Duplicate epoch ID: {item['id']}")
            self.epochs[item["id"]] = (subject, item)
            self.subject_epochs[subject][item["id"]] = item
            if item["start_status"] == "provisional":
                self.provisional_epochs += 1

    def _check_edition_parents(self):
        """Bind each parent's named epoch to the edition's self epoch."""
        for subject, entity in self.index.entities.items():
            if entity["kind"] != "edition":
                continue
            parents = [relation["target"]["id"] for relation in entity["relations"]
                       if relation["type"] == "edition-of" and
                       "index" not in relation["target"]]
            require(len(parents) == 1 and parents[0] in self.subject_epochs,
                    f"Edition needs one local parent for epoch review: {subject}")
            parent = parents[0]
            named = [epoch for epoch in self.subject_epochs[parent].values()
                     if epoch["edition"] == subject]
            self_epochs = [epoch for epoch in self.subject_epochs[subject].values()
                           if epoch["edition"] == subject]
            require(len(named) == len(self_epochs) == 1 and
                    named[0]["start"] == self_epochs[0]["start"] and
                    named[0]["start_status"] == self_epochs[0]["start_status"],
                    f"Parent named edition epoch differs from child self boundary: {subject}")

    def _frame(self, row, path_text):
        require(row["record_type"] == "frame" and path_text == frame_path(row["id"]),
                f"Misplaced source frame: {path_text}")
        subject, epoch_id = row["subject"], row["epoch"]
        require(epoch_id in self.epochs and self.epochs[epoch_id][0] == subject and
                row["edition"] == self.epochs[epoch_id][1]["edition"],
                f"Frame has unknown subject, epoch, or edition: {row['id']}")
        epoch = self.epochs[epoch_id][1]
        start, end = exact_date(row["span"]["start"]), exact_date(row["span"]["end"])
        require(exact_date(epoch["start"]) <= start <= end <= exact_date(epoch["end"]),
                f"Source frame span exceeds its reviewed epoch: {row['id']}")
        require(row["details"]["kind"] == row["family"],
                f"Source frame details differ from family: {row['id']}")
        source = self._source(row["source_ref"])
        require(source.get("publisher") == row["publisher"] and
                source.get("release") == row["source_revision"],
                f"Source frame publisher or revision differs: {row['id']}")
        waves = sorted((exact_date(item["start"]), exact_date(item["end"]))
                       for item in row["known_missing_waves"])
        for i, (wave_start, wave_end) in enumerate(waves):
            require(start <= wave_start <= wave_end <= end and
                    (i == 0 or waves[i - 1][1] < wave_start),
                    f"Invalid or overlapping missing waves: {row['id']}")
        if row["family"] == "metric":
            require(row["details"]["metric"] in self.ontology.terms["metrics"],
                    f"Unknown metric in source frame: {row['id']}")
        elif row["family"] == "implementation":
            target = row["details"]["target"]
            require(target == "population" or target in self._known_targets(subject) or
                    re.fullmatch(r"provisional:[a-z][a-z0-9-]*", target),
                    f"Unbound implementation target: {row['id']}")
        elif row["family"] == "feature":
            require(row["details"]["applicability"] == applicability_path(row["id"]),
                    f"Feature frame lacks canonical applicability path: {row['id']}")
        self._evidence(row["decision"], f"frame {row['id']}")

    def _scope(self, row, frame):
        require(row["scope"].get("epoch") == frame["epoch"],
                f"Partition epoch differs from frame: {row['key']}")
        legacy_row = dict(row)
        legacy_row["scope"] = {key: value for key, value in row["scope"].items()
                               if key != "epoch"}
        return ScopedCoverage._scope(self, legacy_row, frame)

    def _feature_applicability(self, row, path_text, frames):
        frame_id = row["frame"]
        require(row["record_type"] == "feature-applicability" and
                path_text == applicability_path(frame_id) and
                frame_id in frames and frames[frame_id]["family"] == "feature",
                f"Misplaced feature applicability roster: {path_text}")
        frame = frames[frame_id]
        require(row["subject"] == frame["subject"] and
                row["epoch"] == frame["epoch"] and
                row["source_ref"] == frame["source_ref"],
                f"Feature applicability differs from exact frame: {frame_id}")
        pairs = [(item["feature"], item["plane"]) for item in row["pairs"]]
        require(pairs == sorted(set(pairs)),
                f"Feature applicability pairs must be sorted and unique: {frame_id}")
        for feature, plane in pairs:
            key = f"entity:{frame['subject']}:feature:{feature}:{plane}"
            require(key in self.expected and
                    feature in self.ontology.terms["features"] and
                    plane in self.ontology.terms["features"][feature]["planes"],
                    f"Feature applicability names an invalid obligation: {frame_id}")
        self._evidence(row["decision"], f"feature applicability {frame_id}")
        self.applicability[frame_id] = set(pairs)

    def _feature_assignments(self, row, path_text, frame_pairs):
        subject, epoch_id = row["subject"], row["epoch"]
        require(row["record_type"] == "feature-assignments" and
                path_text == assignment_path(subject, epoch_id) and
                epoch_id in self.epochs and self.epochs[epoch_id][0] == subject,
                f"Misplaced feature assignment roster: {path_text}")
        expected = sorted((feature, plane)
                          for feature, term in self.ontology.terms["features"].items()
                          for plane in term["planes"])
        assignments = row["assignments"]
        require([(item["feature"], item["plane"]) for item in assignments] == expected,
                f"Feature assignment roster omits or adds an ontology pair: {subject}/{epoch_id}")
        mapping = {}
        for item in assignments:
            pair = item["feature"], item["plane"]
            frames = item["frames"]
            require(frames == sorted(set(frames)),
                    f"Feature assignment frames must be sorted and unique: {subject}/{epoch_id}")
            actual = frame_pairs.get((subject, epoch_id, pair), set())
            require(set(frames) == actual,
                    f"Feature assignment and frame applicability differ: {subject}/{epoch_id}/{pair}")
            require((item["state"] == "assigned") == bool(frames),
                    f"Feature assignment state differs from frame set: {subject}/{epoch_id}/{pair}")
            if not frames:
                self.open_assignments += 1
            mapping[pair] = set(frames)
        self.assignments[subject, epoch_id] = mapping

    def _partition(self, row, path_text, frame, ledger):
        require(row["record_type"] == "partition" and
                row["id"] == canonical_hash({"key": row["key"], "scope": row["scope"]}) and
                path_text == partition_path(row["id"]),
                f"Noncanonical partition ID/path: {path_text}")
        self._scope(row, frame)
        epoch = self.epochs[frame["epoch"]][1]
        start, end = exact_date(row["start"]), exact_date(row["end"])
        require(start == exact_date(epoch["start"]) and
                end == exact_date(epoch["end"]),
                f"Partition does not tile exact epoch window: {row['key']}")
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
                require(cell["evidence"] is not None,
                        f"Terminal cell lacks evidence: {cell['id']}")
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
                require(not cell["claims"],
                        f"Non-established cell cannot assert claims: {cell['id']}")
            if outcome == "inapplicable":
                require(first >= exact_date(frame["span"]["start"]) and
                        last <= exact_date(frame["span"]["end"]) and
                        all(last < exact_date(wave["start"]) or
                            first > exact_date(wave["end"])
                            for wave in frame["known_missing_waves"]),
                        f"Inapplicable cell exceeds source frame span or crosses missing wave: {cell['id']}")
            if outcome in {"disputed-after-search", "unavailable-after-search"}:
                require(cell["reconsider_on"],
                        f"Uncertainty needs reconsideration trigger: {cell['id']}")
            counts[outcome] += 1
            previous = last
        require(previous == end, f"Cell partition stops before epoch end: {row['key']}")
        return counts

    def validate(self):
        self._begin_run()
        inventory_path = (BASE / "inventory.json").as_posix()
        inventory = self._load(inventory_path)
        require(inventory["record_type"] == "inventory", "Expected scoped v2 inventory")
        self.cutoff = exact_date(inventory["research_cutoff"])
        discovery = (self.index.discovery or {}).get("cutoff")
        require(discovery is not None and inventory["discovery_cutoff"] == discovery and
                exact_date(discovery) < self.cutoff,
                "Research cutoff must follow the exact discovery cutoff")
        for field, expected in (("entities", sorted(self.index.entities)),
                                ("candidates", sorted(self.index.candidates)),
                                ("expected_obligations", sorted(self.expected))):
            require(inventory[field] == expected,
                    f"Inventory {field} differs from frozen structural census")
        folders = (("frames", "frames"), ("partitions", "partitions"),
                   ("epochs", "epochs"),
                   ("feature_applicability", "feature-applicability"),
                   ("feature_assignments", "feature-assignments"))
        for field, folder in folders:
            listed = inventory[field]
            require(listed == sorted(set(listed)),
                    f"Inventory {field} paths must be sorted and unique")
            directory = self.root.joinpath(*(BASE / folder).parts)
            require(not directory.exists() or
                    (directory.is_dir() and directory.resolve() == directory),
                    f"Linked or non-directory inventory folder: {directory}")
            actual = sorted(path.relative_to(self.root).as_posix()
                            for path in directory.rglob("*")
                            if path.is_file() or path.is_symlink()) if directory.exists() else []
            require(actual == listed, f"Unlisted or missing {field} files")
        v2_root = self.root.joinpath(*BASE.parts)
        actual_v2 = {path.relative_to(self.root).as_posix()
                     for path in v2_root.rglob("*")
                     if not path.is_dir() or path.is_symlink()}
        listed_v2 = {(BASE / "inventory.json").as_posix()}
        for field, _ in folders:
            listed_v2.update(inventory[field])
        require(actual_v2 == listed_v2,
                "Unlisted or missing files under scoped coverage v2 root")
        expected_subjects = {identifier for identifier, entity in self.index.entities.items()
                             if entity["kind"] in LANGUAGE_KINDS}
        require(set(inventory["epochs"]) == {epoch_path(s) for s in expected_subjects},
                "Subject epoch roster omits an admitted language-like entity")
        for path_text in inventory["epochs"]:
            self._epoch_roster(self._load(path_text), path_text)
        self._check_edition_parents()
        frames = {}
        frames_by_family = defaultdict(set)
        frames_by_metric = defaultdict(set)
        for path_text in inventory["frames"]:
            row = self._load(path_text)
            self._frame(row, path_text)
            require(row["id"] not in frames, f"Duplicate source frame ID: {row['id']}")
            frames[row["id"]] = row
            frames_by_family[row["subject"], row["epoch"], row["family"]].add(row["id"])
            if row["family"] == "metric":
                frames_by_metric[row["subject"], row["epoch"], row["details"]["metric"]].add(row["id"])
        require(set(inventory["feature_applicability"]) ==
                {applicability_path(fid) for fid, frame in frames.items()
                 if frame["family"] == "feature"},
                "Feature applicability roster differs from feature frames")
        frame_pairs = defaultdict(set)
        for path_text in inventory["feature_applicability"]:
            row = self._load(path_text)
            self._feature_applicability(row, path_text, frames)
            for pair in self.applicability[row["frame"]]:
                frame_pairs[row["subject"], row["epoch"], pair].add(row["frame"])
        require(set(inventory["feature_assignments"]) ==
                {assignment_path(subject, epoch)
                 for subject, epochs in self.subject_epochs.items() for epoch in epochs},
                "Feature assignment roster omits a subject epoch")
        for path_text in inventory["feature_assignments"]:
            self._feature_assignments(self._load(path_text), path_text, frame_pairs)
        ledger = Ledger(self.root, index=self.index, ontology=self.ontology)
        counts = Counter()
        used = set()
        represented = defaultdict(set)
        for path_text in inventory["partitions"]:
            row = self._load(path_text)
            frame_id = row["scope"].get("frame")
            require(frame_id in frames, f"Unknown source frame in partition: {path_text}")
            frame = frames[frame_id]
            epoch_id = row["scope"].get("epoch")
            signature = epoch_id, frame_id
            require(signature not in represented[row["key"]],
                    f"Duplicate scoped frame partition: {path_text}")
            represented[row["key"]].add(signature)
            used.add(frame_id)
            counts.update(self._partition(row, path_text, frame, ledger))
        require(used == set(frames), "Every declared source frame needs a scoped partition")
        missing_epoch = 0
        # Family and implementation histories stay in the census, but
        # only languages, dialects and editions may have v2 epochs.
        supported_expected = {key for key in self.expected
                              if family_of(key) in SUPPORTED and key.split(":")[1] in expected_subjects}
        for key in supported_expected:
            family = family_of(key)
            subject = key.split(":")[1]
            for epoch_id in self.subject_epochs[subject]:
                actual = {frame_id for eid, frame_id in represented.get(key, set())
                          if eid == epoch_id}
                if family == "feature":
                    pair = tuple(key.split(":")[3:5])
                    relevant = self.assignments[subject, epoch_id][pair]
                elif family == "metric":
                    relevant = frames_by_metric[subject, epoch_id, key.split(":")[3]]
                else:
                    relevant = frames_by_family[subject, epoch_id, family]
                require(actual == relevant,
                        f"Scoped obligation omits or adds a declared source frame: {key}/{epoch_id}")
                if not actual:
                    missing_epoch += 1
                if family == "implementation" and actual:
                    targets = {frames[fid]["details"]["target"] for fid in actual}
                    require("population" in targets and self._known_targets(subject) <= targets,
                            f"Implementation roster lacks population or known target: {key}/{epoch_id}")
        missing_supported = supported_expected - set(represented)
        unsupported_expected = set(self.expected) - supported_expected
        open_cells = counts["investigating"] + counts["unperformed"]
        return {"valid_shape": True, "schema": VERSION,
                "expected_structural_obligations": len(self.expected),
                "represented_obligations": len(represented),
                "missing_supported_obligations": len(missing_supported),
                "missing_epoch_obligations": missing_epoch,
                "unsupported_structural_obligations": len(unsupported_expected),
                "provisional_epoch_boundaries": self.provisional_epochs,
                "open_feature_assignments": self.open_assignments,
                "complete_shape": not (missing_epoch or unsupported_expected or
                                       self.provisional_epochs or self.open_assignments or open_cells),
                "source_frames": len(frames),
                "scoped_partitions": len(inventory["partitions"]),
                "cells_by_outcome": dict(sorted(counts.items())),
                "release_qualified": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        result = ScopedCoverageV2(args.root).validate()
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"Language Index scoped coverage v2: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
