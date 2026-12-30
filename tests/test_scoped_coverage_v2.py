"""Synthetic epoch and reciprocal feature-roster challenges for v2."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from index import Index
from obligations import expected_obligations
from ontology import Ontology
from scoped_coverage import CoverageError, canonical_hash
from scoped_coverage_v2 import (ScopedCoverageV2, applicability_path,
                                assignment_path, epoch_path, frame_path,
                                partition_path)
from tests import test_scoped_coverage as legacy

LANGUAGE = legacy.LANGUAGE
EDITION_1 = legacy.EDITION_1
SOURCE = legacy.SOURCE


class ScopedCoverageV2Tests(unittest.TestCase):
    def setUp(self):
        # Reuse the v1 synthetic source/claim/domain fixture, never its v1 records.
        self.base = legacy.ScopedCoverageTests(
            "test_valid_scoped_metric_keeps_later_period_unobserved")
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.root = self.base.root
        shutil.copyfile(ROOT / "schemas/domain/scoped-coverage-v2.schema.json",
                        self.root / "schemas/domain/scoped-coverage-v2.schema.json")
        self.cutoff = "2026-12-11"
        self.base.frame["schema"] = "scoped-coverage-v2"
        self.base.part["schema"] = "scoped-coverage-v2"
        self.parent_roster = self._roster(LANGUAGE, "unversioned", "1965-01-01")
        self.rosters = {LANGUAGE: self.parent_roster}
        self.epoch = self.parent_roster["epochs"][0]["id"]
        self.base.frame["epoch"] = self.epoch
        self.base.part["scope"]["epoch"] = self.epoch
        self.assignment_rosters = {
            (LANGUAGE, self.epoch): self._assignments(LANGUAGE, self.epoch)}
        self.applicability = {}
        self.extra_partitions = []
        self._save()

    def _roster(self, subject, edition, start):
        epoch_id = canonical_hash({"subject": subject, "edition": edition,
                                   "start": start, "end": self.cutoff})
        return {"schema": "scoped-coverage-v2", "record_type": "subject-epochs",
                "subject": subject, "research_cutoff": self.cutoff,
                "parent_horizon": {
                    "start": start, "start_status": "reviewed",
                    "start_basis": "Dated synthetic authority and earlier archive search.",
                    "search_pathways": ["Synthetic publisher archive"],
                    "decision": self.base._pair(f"parent-{subject}")},
                "epochs": [{"id": epoch_id, "edition": edition,
                            "start": start, "end": self.cutoff,
                            "start_status": "reviewed",
                            "boundary_basis": "Dated synthetic source boundary.",
                            "search_pathways": ["Synthetic publisher chronology"],
                            "decision": self.base._pair(f"epoch-{subject}-{edition}")}]}

    def _assignments(self, subject, epoch):
        return {"schema": "scoped-coverage-v2", "record_type": "feature-assignments",
                "subject": subject, "epoch": epoch, "ontology_version": "ontology-v1",
                "assignments": [{"feature": feature, "plane": plane, "frames": [],
                                 "state": "unperformed-source-search"}
                                for feature, term in sorted(self.base.ontology.terms["features"].items())
                                for plane in sorted(term["planes"])]}

    def _hash_partition(self, part):
        part["id"] = canonical_hash({"key": part["key"], "scope": part["scope"]})
        for cell in part["cells"]:
            cell["id"] = canonical_hash({"partition": part["id"],
                                         "start": cell["start"], "end": cell["end"]})

    def _save(self):
        self._hash_partition(self.base.part)
        for part in self.extra_partitions:
            self._hash_partition(part)
        v2 = self.root / "research/coverage/v2"
        if v2.exists():
            shutil.rmtree(v2)
        for subject, row in self.rosters.items():
            self.base._write(epoch_path(subject), row)
        self.base._write(frame_path(self.base.frame["id"]), self.base.frame)
        for frame_id, row in self.applicability.items():
            self.base._write(applicability_path(frame_id), row)
        for (subject, epoch), row in self.assignment_rosters.items():
            self.base._write(assignment_path(subject, epoch), row)
        partitions = [self.base.part, *self.extra_partitions]
        for part in partitions:
            self.base._write(partition_path(part["id"]), part)
        inventory = {
            "schema": "scoped-coverage-v2", "record_type": "inventory",
            "ontology_version": "ontology-v1", "discovery_cutoff": "2026-12-10",
            "research_cutoff": self.cutoff,
            "entities": sorted(self.base.index.entities),
            "candidates": sorted(self.base.index.candidates),
            "expected_obligations": sorted(dict(expected_obligations(
                self.base.index, self.base.ontology))),
            "epochs": sorted(epoch_path(subject) for subject in self.rosters),
            "frames": [frame_path(self.base.frame["id"])],
            "partitions": sorted(partition_path(part["id"]) for part in partitions),
            "feature_applicability": sorted(applicability_path(fid)
                                            for fid in self.applicability),
            "feature_assignments": sorted(assignment_path(subject, epoch)
                                          for subject, epoch in self.assignment_rosters),
        }
        self.base._write("research/coverage/v2/inventory.json", inventory)

    def _validate(self):
        return ScopedCoverageV2(self.root, index=self.base.index,
                                ontology=self.base.ontology).validate()

    def _add_edition(self):
        self.base.index.entities[EDITION_1] = {
            "id": EDITION_1, "kind": "edition",
            "relations": [{"type": "edition-of", "target": {"id": LANGUAGE}}]}
        edition = self._roster(EDITION_1, EDITION_1, "1980-01-01")
        self.edition_roster = edition
        self.rosters[EDITION_1] = edition
        self.assignment_rosters[EDITION_1, edition["epochs"][0]["id"]] = \
            self._assignments(EDITION_1, edition["epochs"][0]["id"])
        named = deepcopy(edition["epochs"][0])
        named["id"] = canonical_hash({"subject": LANGUAGE, "edition": EDITION_1,
                                      "start": named["start"], "end": named["end"]})
        self.assignment_rosters[LANGUAGE, named["id"]] = self._assignments(LANGUAGE, named["id"])
        self.parent_roster["epochs"] = sorted(
            [*self.parent_roster["epochs"], named], key=lambda row: row["edition"])
        return named

    def _feature_frame(self):
        first = self.base.part["cells"][0]
        first.update(outcome="unperformed", claims=[], basis="Source search remains open.",
                     reconsider_on=[], evidence=None)
        self.base.frame["family"] = "feature"
        self.base.frame["details"] = {
            "kind": "feature", "boundary": "Synthetic exact feature source",
            "applicability": applicability_path(self.base.frame["id"])}
        self.base.part["key"] = f"entity:{LANGUAGE}:feature:feature.one:native"
        self.base.part["scope"] = {"frame": self.base.frame["id"],
                                   "epoch": self.epoch, "edition": "unversioned",
                                   "feature": "feature.one", "plane": "native"}
        self.applicability[self.base.frame["id"]] = {
            "schema": "scoped-coverage-v2", "record_type": "feature-applicability",
            "frame": self.base.frame["id"], "subject": LANGUAGE,
            "epoch": self.epoch, "source_ref": SOURCE,
            "pairs": [{"feature": "feature.one", "plane": "native",
                       "locator": "Synthetic manual, section 1",
                       "basis": "Section describes this exact feature and plane."}],
            "decision": self.base._pair("feature-applicability")}
        assignment = self.assignment_rosters[LANGUAGE, self.epoch]["assignments"][0]
        assignment.update(frames=[self.base.frame["id"]], state="assigned")

    def test_revalidation_reloads_domain_findings_and_discards_old_epochs(self):
        validator = ScopedCoverageV2(self.root, index=self.base.index,
                                     ontology=self.base.ontology)
        first = validator.validate()
        self.assertEqual(validator.validate(), first)
        observation = self.base.observation
        uid = observation["id"]
        path = f"registry/observations/{uid[:2]}/{uid}.json"
        self.base._write(path, dict(observation, value="13"))
        with self.assertRaisesRegex(CoverageError, "Claim does not match"):
            validator.validate()
        self.base._write(path, observation)
        self.assertEqual(validator.validate(), first)

    def test_family_and_implementation_history_cannot_take_a_language_epoch(self):
        before = self._validate()
        for uid, kind in (("8" * 32, "family"), ("9" * 32, "implementation")):
            self.base.index.entities[uid] = {"id": uid, "kind": kind, "relations": []}
        self._save()
        after = self._validate()
        for key in ("missing_supported_obligations", "missing_epoch_obligations",
                    "represented_obligations"):
            self.assertEqual(after[key], before[key])
        added = after["expected_structural_obligations"] - before["expected_structural_obligations"]
        self.assertGreater(added, 0)
        self.assertEqual(after["unsupported_structural_obligations"],
                         before["unsupported_structural_obligations"] + added)
        self.assertFalse(after["complete_shape"])
        self.assertFalse(after["release_qualified"])

    def _filesystem_census(self):
        declaration = {"snapshot": "demo", "campaign": "demo", "cutoff": "2026-12-10",
                       "scope": "Synthetic population", "method": "Synthetic discovery",
                       "limitations": ["Synthetic data only"]}
        for name in ("current", "snapshots/demo"):
            self.base._write(f"registry/coverage/{name}.json", declaration)
        self.base.index = Index(self.root)
        self.base.ontology = Ontology(self.root)
        self.assignment_rosters[LANGUAGE, self.epoch] = self._assignments(LANGUAGE, self.epoch)
        self._save()

    def _write_family(self):
        uid = "9" * 32
        return self.base._write(f"registry/entities/{uid[:2]}/{uid}.json", {
            "id": uid, "kind": "family", "name": "Synthetic family", "aliases": [],
            "state": "active", "relations": [],
            "identity_claim": {"kind": "claim", "id": "family-identity", "revision": 1}})

    def _write_application(self):
        return self.base._write("ontology/v1/applications/general.json", {
            "version": "ontology-v1", "kind": "application", "id": "general",
            "label": "General", "definition": "Additional synthetic application."})

    def test_reload_filesystem_census_between_calls_and_before_first_call(self):
        self._filesystem_census()
        reused = ScopedCoverageV2(self.root)
        self.assertEqual(reused.validate()["expected_structural_obligations"], 28)
        pending = ScopedCoverageV2(self.root)
        self._write_family()
        for validator in (reused, pending, ScopedCoverageV2(self.root)):
            with self.assertRaisesRegex(CoverageError, "Inventory entities differs"):
                validator.validate()
        self.base.index = Index(self.root)
        self._save()
        expanded = reused.validate()
        self.assertEqual(expanded["expected_structural_obligations"], 37)
        self.assertEqual(expanded, ScopedCoverageV2(self.root).validate())

        self._write_application()
        for validator in (reused, ScopedCoverageV2(self.root)):
            with self.assertRaisesRegex(CoverageError, "expected_obligations differs"):
                validator.validate()
        self.base.ontology = Ontology(self.root)
        self._save()
        updated = reused.validate()
        self.assertEqual(updated["expected_structural_obligations"], 38)
        self.assertEqual(updated, ScopedCoverageV2(self.root).validate())
        self.assertFalse(updated["release_qualified"])

    def test_partial_injection_keeps_only_supplied_census_inputs(self):
        self._filesystem_census()
        fixed_index = ScopedCoverageV2(self.root, index=self.base.index)
        fixed_ontology = ScopedCoverageV2(self.root, ontology=self.base.ontology)
        original = fixed_index.validate()
        self.assertEqual(fixed_ontology.validate(), original)
        family = self._write_family()
        self.assertEqual(fixed_index.validate(), original)
        self.assertIs(fixed_index.index, self.base.index)
        with self.assertRaisesRegex(CoverageError, "Inventory entities differs"):
            fixed_ontology.validate()
        family.unlink()
        self._write_application()
        self.assertEqual(fixed_ontology.validate(), original)
        self.assertIs(fixed_ontology.ontology, self.base.ontology)
        with self.assertRaisesRegex(CoverageError, "expected_obligations differs"):
            fixed_index.validate()

    def test_revalidation_reloads_schemas_even_with_injected_census(self):
        validator = ScopedCoverageV2(self.root, index=self.base.index, ontology=self.base.ontology)
        original = validator.validate()
        current = self.root / "schemas/domain/scoped-coverage-v2.schema.json"
        raw = current.read_bytes()
        schema = json.loads(raw)
        schema["$defs"]["inventory"]["properties"]["research_cutoff"] = {"const": "2000-01-01"}
        current.write_text(json.dumps(schema), encoding="utf-8")
        with self.assertRaisesRegex(CoverageError, "Scoped coverage schema rejected"):
            validator.validate()
        current.write_bytes(raw)
        self.assertEqual(validator.validate(), original)
        legacy_schema = self.root / "schemas/domain/scoped-coverage-v1.schema.json"
        legacy_raw = legacy_schema.read_bytes()
        legacy_schema.unlink()
        with self.assertRaisesRegex(CoverageError, "Missing or linked scoped-coverage schema"):
            validator.validate()
        legacy_schema.write_bytes(legacy_raw)
        self.assertEqual(validator.validate(), original)

    def test_valid_metric_keeps_parent_epoch_and_release_closed(self):
        result = self._validate()
        self.assertTrue(result["valid_shape"])
        self.assertEqual(result["schema"], "scoped-coverage-v2")
        self.assertEqual(result["provisional_epoch_boundaries"], 0)
        self.assertFalse(result["complete_shape"])
        self.assertFalse(result["release_qualified"])

    def test_named_child_preserves_unversioned_parent_epoch(self):
        self._add_edition()
        self._save()
        self.assertTrue(self._validate()["valid_shape"])
        self.parent_roster["epochs"] = [item for item in self.parent_roster["epochs"]
                                         if item["edition"] != "unversioned"]
        self._save()
        with self.assertRaisesRegex(CoverageError, "omits or duplicates"):
            self._validate()

    def test_parent_named_boundary_must_match_child_self_boundary(self):
        named = self._add_edition()
        old_id = named["id"]
        named["start"] = "1965-01-01"
        named["id"] = canonical_hash({"subject": LANGUAGE, "edition": EDITION_1,
                                      "start": named["start"], "end": named["end"]})
        self.assignment_rosters.pop((LANGUAGE, old_id))
        self.assignment_rosters[LANGUAGE, named["id"]] = self._assignments(
            LANGUAGE, named["id"])
        self._save()
        with self.assertRaisesRegex(CoverageError, "differs from child self boundary"):
            self._validate()

    def test_edition_with_two_local_parents_is_rejected(self):
        self._add_edition()
        second = "7" * 32
        self.base.index.entities[second] = {
            "id": second, "kind": "language", "relations": []}
        self.base.index.entities[EDITION_1]["relations"].append(
            {"type": "edition-of", "target": {"id": second}})
        roster = self._roster(second, "unversioned", "1965-01-01")
        named = deepcopy(self.edition_roster["epochs"][0])
        named["id"] = canonical_hash({"subject": second, "edition": EDITION_1,
                                      "start": named["start"], "end": named["end"]})
        roster["epochs"] = sorted([*roster["epochs"], named],
                                  key=lambda row: row["edition"])
        self.rosters[second] = roster
        for item in roster["epochs"]:
            self.assignment_rosters[second, item["id"]] = self._assignments(
                second, item["id"])
        self._save()
        with self.assertRaisesRegex(CoverageError, "one local parent"):
            self._validate()

    def test_frame_cannot_predate_its_named_epoch(self):
        self._add_edition()
        self.base.frame["epoch"] = next(item["id"] for item in self.parent_roster["epochs"]
                                        if item["edition"] == EDITION_1)
        self.base.frame["edition"] = EDITION_1
        self.base.part["scope"].update(epoch=self.base.frame["epoch"], edition=EDITION_1)
        self.base.part["start"] = "1980-01-01"
        self.base.part["cells"] = [{"id": "", "start": "1980-01-01", "end": self.cutoff,
                                    "outcome": "unperformed", "claims": [],
                                    "basis": "Synthetic edition search remains open.",
                                    "reconsider_on": [], "evidence": None}]
        self.base.frame["span"] = {"start": "1979-01-01", "end": "1980-12-31"}
        self._save()
        with self.assertRaisesRegex(CoverageError, "span exceeds its reviewed epoch"):
            self._validate()

    def test_provisional_parent_boundary_cannot_complete_shape(self):
        self.parent_roster["parent_horizon"]["start_status"] = "provisional"
        self.parent_roster["epochs"][0]["start_status"] = "provisional"
        self._save()
        result = self._validate()
        self.assertGreater(result["provisional_epoch_boundaries"], 0)
        self.assertFalse(result["complete_shape"])

    def test_inapplicable_cell_outside_frame_span_is_rejected(self):
        second = self.base.part["cells"][1]
        second.update(outcome="inapplicable", reconsider_on=[],
                      basis="Synthetic proposed inapplicability outside 1965 frame.")
        self._save()
        with self.assertRaisesRegex(CoverageError, "Inapplicable cell exceeds"):
            self._validate()

    def test_feature_frame_has_exact_reciprocal_pair(self):
        self._feature_frame()
        self._save()
        result = self._validate()
        self.assertTrue(result["valid_shape"])
        self.assertEqual(result["open_feature_assignments"], 0)
        self.assertFalse(result["release_qualified"])

    def test_narrow_feature_frame_does_not_cover_other_pair(self):
        self.base.ontology.terms["features"]["feature.one"]["planes"] = ["native", "standard-library"]
        self.base.ontology.planes["standard-library"] = {}
        self.assignment_rosters[LANGUAGE, self.epoch] = self._assignments(LANGUAGE, self.epoch)
        self._feature_frame()
        self._save()
        result = self._validate()
        self.assertEqual(result["open_feature_assignments"], 1)
        self.assertGreater(result["missing_epoch_obligations"], 0)
        self.assertFalse(result["complete_shape"])
        second = deepcopy(self.base.part)
        second["scope"]["plane"] = "standard-library"
        second["key"] = f"entity:{LANGUAGE}:feature:feature.one:standard-library"
        self.extra_partitions.append(second)
        self._save()
        with self.assertRaisesRegex(CoverageError, "omits or adds a declared source frame"):
            self._validate()

    def test_missing_applicability_and_assignment_are_rejected(self):
        self._feature_frame()
        self.applicability.clear()
        self._save()
        with self.assertRaisesRegex(CoverageError, "applicability roster differs"):
            self._validate()
        self._feature_frame()
        self.assignment_rosters[LANGUAGE, self.epoch]["assignments"] = []
        self._save()
        with self.assertRaisesRegex(CoverageError, "schema rejected"):
            self._validate()

    def test_unknown_or_duplicate_feature_pair_is_rejected(self):
        self._feature_frame()
        pair = self.applicability[self.base.frame["id"]]["pairs"][0]
        self.applicability[self.base.frame["id"]]["pairs"] = [pair, deepcopy(pair)]
        self._save()
        with self.assertRaisesRegex(CoverageError, "sorted and unique"):
            self._validate()
        self.applicability[self.base.frame["id"]]["pairs"] = [
            {**pair, "plane": "unknown"}]
        self._save()
        with self.assertRaisesRegex(CoverageError, "invalid obligation"):
            self._validate()

    def test_assignment_must_enumerate_entire_feature_product(self):
        self.base.ontology.terms["features"]["feature.one"]["planes"] = ["native", "standard-library"]
        self.base.ontology.planes["standard-library"] = {}
        self.assignment_rosters[LANGUAGE, self.epoch] = self._assignments(LANGUAGE, self.epoch)
        self._feature_frame()
        self.assignment_rosters[LANGUAGE, self.epoch]["assignments"].pop()
        self._save()
        with self.assertRaisesRegex(CoverageError, "omits or adds an ontology pair"):
            self._validate()

    def test_forged_epoch_id_and_unlisted_roster_fail(self):
        self.parent_roster["epochs"][0]["id"] = "f" * 64
        self._save()
        with self.assertRaisesRegex(CoverageError, "Noncanonical epoch ID"):
            self._validate()
        self.parent_roster["epochs"][0]["id"] = self.epoch
        self._save()
        self.base._write("research/coverage/v2/epochs/" + "f" * 32 + ".json",
                         self.parent_roster)
        with self.assertRaisesRegex(CoverageError, "Unlisted or missing epochs files"):
            self._validate()

    def test_unexpected_file_in_unknown_v2_folder_is_rejected(self):
        self.base._write("research/coverage/v2/hidden/unlisted.json",
                         self.parent_roster)
        with self.assertRaisesRegex(CoverageError, "Unlisted or missing files under"):
            self._validate()

    def test_partition_epoch_must_match_exact_frame(self):
        self.base.part["scope"]["epoch"] = "f" * 64
        self._save()
        with self.assertRaisesRegex(CoverageError, "Partition epoch differs"):
            self._validate()

    def test_tampered_epoch_receipt_is_rejected(self):
        path = self.parent_roster["epochs"][0]["decision"]["review"]["artifact"]["path"]
        (self.root / path).write_text("tampered", encoding="utf-8")
        with self.assertRaisesRegex(CoverageError, "Artifact digest differs"):
            self._validate()


if __name__ == "__main__":
    unittest.main()
