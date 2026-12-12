"""Synthetic scoped-window, evidence, and roster challenges."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import unittest
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from obligations import expected_obligations
from scoped_coverage import ScopedCoverage, CoverageError, canonical_hash, frame_path, partition_path
from observations import ObservationRegistry, claim_value as observation_claim_value
from features import FeatureRegistry, claim_value as feature_claim_value, expected_scope as feature_scope
from tests.test_ontology import fixture as ontology_fixture


LANGUAGE = "1" * 32
EDITION_1 = "2" * 32
EDITION_2 = "3" * 32
IMPLEMENTATION = "4" * 32
OBSERVATION = "5" * 32
FINDING = "6" * 32
CLAIM = {"kind": "claim", "id": "metric-1965", "revision": 1}
SOURCE = {"kind": "source", "id": "publisher-wave", "revision": 1}


class ScopedCoverageTests(unittest.TestCase):
    def setUp(self):
        sandbox = ROOT / "build"
        sandbox.mkdir(exist_ok=True)
        self.root = sandbox / ("scoped-coverage-" + uuid4().hex)
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root))
        schema = self.root / "schemas/domain/scoped-coverage-v1.schema.json"
        schema.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "schemas/domain/scoped-coverage-v1.schema.json", schema)
        shutil.copyfile(ROOT / "schemas/domain/observations-v1.schema.json",
                        schema.parent / "observations-v1.schema.json")
        shutil.copyfile(ROOT / "schemas/domain/features-v1.schema.json",
                        schema.parent / "features-v1.schema.json")
        ontology_fixture(self.root)
        self._write(f"registry/entities/{LANGUAGE[:2]}/{LANGUAGE}.json",
                    {"id": LANGUAGE, "kind": "language", "name": "Synthetic language",
                     "state": "active", "aliases": [], "relations": [],
                     "identity_claim": {"kind": "claim", "id": "synthetic-identity", "revision": 1}})
        self.index = SimpleNamespace(
            entities={LANGUAGE: {"id": LANGUAGE, "kind": "language", "relations": []}},
            candidates={}, discovery={"cutoff": "2026-12-10"})
        self.ontology = SimpleNamespace(
            terms={"metrics": {"repositories.active": {}},
                   "features": {"feature.one": {"planes": ["native"]}},
                   "applications": {}, "industries": {}}, planes={"native": {}})
        self._write("sces/records/source/publisher-wave--1.json", {
            **SOURCE, "title": "Synthetic publisher wave", "publisher": "Original publisher",
            "release": "1965 wave", "published": "1965", "locator": "https://example.test/1965",
            "role": "primary-study", "origin": "synthetic-study", "scope": {"period": "1965"},
            "access": "public", "reuse": "Synthetic fixture only", "upstream": [],
            "revalidation": {"due": "2027-01-01T00:00:00Z", "triggers": ["Fixture revision"]}})
        self.method = {
            "schema": "observations-v1", "record_type": "method", "id": "fixture.method",
            "revision": 1, "kind": "source-reported", "title": "Reported repository count",
            "corpus": "Synthetic corpus", "population": "fixture.population", "unit": "repositories",
            "denominator": "Eligible repositories", "classifier": "Synthetic classifier",
            "filters": [], "algorithm": "Read publisher wave", "source_refs": [SOURCE],
            "scope": {"corpus": "fixture", "classifier": "fixture"},
            "limitations": ["Synthetic fixture only"]}
        self._write("research/methods/fixture.method--1.json", self.method)
        self.observation = {
            "schema": "observations-v1", "record_type": "observation", "id": OBSERVATION,
            "subject": LANGUAGE, "metric": "repositories.active",
            "method": {"id": "fixture.method", "revision": 1},
            "period": {"precision": "year", "start": "1965-01-01", "end": "1965-12-31"},
            "geography": "fixture.region", "population": "fixture.population",
            "value": "12", "unit": "repositories", "denominator": "100",
            "uncertainty": {"kind": "not-reported"},
            "observation_class": "source-reported-observation", "source_refs": [SOURCE],
            "input_observations": [], "scope": {"source-frame": "wave_1965"},
            "claim": CLAIM, "limitations": ["Synthetic fixture only"]}
        self._write(f"registry/observations/{OBSERVATION[:2]}/{OBSERVATION}.json",
                    self.observation)
        metric_scope = ObservationRegistry.observation_scope(None, self.observation, self.method)
        self._write("sces/records/claim/metric-1965--1.json",
                    {**CLAIM, "subject": "e-" + LANGUAGE, "predicate": "empirical-observation",
                     "statement": "Synthetic 1965 publisher wave reported 12 repositories.",
                     "value": observation_claim_value(self.observation),
                     "category": "reported", "modality": "descriptive", "polarity": "affirmative",
                     "scope": metric_scope, "conditions": [], "limitations": ["Synthetic fixture"],
                     "risks": [], "corroboration_required": False,
                     "revalidation": {"due": "2027-01-01T00:00:00Z", "triggers": ["Fixture revision"]}})
        self._write("sces/records/disposition/metric-assessment--1.json",
                    {"kind": "disposition", "id": "metric-assessment", "revision": 1,
                     "target": CLAIM, "evidence": "supported",
                     "verification": "independently-reviewed"})
        self._write("sces/publication.json", {"claims": [CLAIM]})
        self.frame = {
            "schema": "scoped-coverage-v1", "record_type": "frame", "id": "wave-1965",
            "subject": LANGUAGE, "family": "metric", "edition": "unversioned",
            "publisher": "Original publisher", "source_ref": SOURCE,
            "source_revision": "1965 wave", "archive_path": "Publisher wave index, 1965",
            "access_limit": "Original source inspected; later waves sought separately.",
            "span": {"start": "1965-01-01", "end": "1965-12-31"},
            "known_missing_waves": [],
            "details": {"kind": "metric", "metric": "repositories.active",
                        "counted_unit": "repositories", "population": "fixture.population",
                        "geography": "fixture.region", "industry": "all",
                        "method_revision": "fixture.method.r1",
                        "observation_class": "source-reported-observation"},
            "decision": self._pair("frame")}
        self.part = {
            "schema": "scoped-coverage-v1", "record_type": "partition", "id": "",
            "key": f"entity:{LANGUAGE}:metric:repositories.active",
            "scope": {"frame": "wave-1965", "edition": "unversioned",
                      "counted_unit": "repositories", "population": "fixture.population",
                      "geography": "fixture.region", "industry": "all",
                      "method_revision": "fixture.method.r1",
                      "observation_class": "source-reported-observation"},
            "start": "1965-01-01", "end": "2026-12-11",
            "start_basis": {"dated_evidence": "Dated original 1965 wave",
                            "earlier_search_pathways": ["Publisher archive before 1965"],
                            "evidence": self._pair("start")},
            "cells": [
                {"id": "", "start": "1965-01-01", "end": "1965-12-31",
                 "outcome": "established", "claims": [CLAIM],
                 "basis": "Exact reported 1965 wave, not a later observation.",
                 "reconsider_on": [], "evidence": self._pair("cell-one")},
                {"id": "", "start": "1966-01-01", "end": "2026-12-11",
                 "outcome": "unavailable-after-search", "claims": [],
                 "basis": "No compatible later observation identified in the retained search.",
                 "reconsider_on": ["A compatible original wave becomes accessible."],
                 "evidence": self._pair("cell-two")},
            ]}
        self._save_records()

    def _write(self, relative, row):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(row, sort_keys=True), encoding="utf-8")
        return path

    def _pair(self, label):
        pair = {}
        for role in ("search", "review"):
            artifacts = {}
            for kind in ("artifact", "receipt"):
                path = f"research/evidence/{label}-{role}-{kind}.txt"
                data = f"{label} {role} {kind} inspected execution\n".encode()
                target = self.root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                artifacts[kind] = {"path": path, "sha256": sha256(data).hexdigest()}
            if role == "search":
                pair[role] = {"execution": f"{label}-research",
                              "timestamp": "2026-12-10T10:00:00Z",
                              "locator": "Original publisher archive", "assessment": "Inspected exact source path.",
                              **artifacts}
            else:
                pair[role] = {"execution": f"{label}-review",
                              "timestamp": "2026-12-10T10:05:00Z",
                              "assessment": "Independently challenged the search boundary.",
                              "countersearch": "Checked alternate publisher index.", **artifacts}
        return pair

    def _save_records(self):
        old = getattr(self, "written_partition", None)
        if old is not None and old.exists():
            old.unlink()
        self.part["id"] = canonical_hash({"key": self.part["key"], "scope": self.part["scope"]})
        for cell in self.part["cells"]:
            cell["id"] = canonical_hash({"partition": self.part["id"],
                                         "start": cell["start"], "end": cell["end"]})
        self._write(frame_path(self.frame["id"]), self.frame)
        self.written_partition = self._write(partition_path(self.part["id"]), self.part)
        self.inventory = {
            "schema": "scoped-coverage-v1", "record_type": "inventory",
            "ontology_version": "ontology-v1", "discovery_cutoff": "2026-12-10",
            "research_cutoff": "2026-12-11",
            "entities": sorted(self.index.entities), "candidates": sorted(self.index.candidates),
            "expected_obligations": sorted(dict(expected_obligations(self.index, self.ontology))),
            "frames": [frame_path(self.frame["id"])],
            "partitions": [partition_path(self.part["id"])]}
        self._write("research/coverage/v1/inventory.json", self.inventory)

    def _validate(self):
        return ScopedCoverage(self.root, index=self.index, ontology=self.ontology).validate()

    def _sces_scope(self):
        path = ROOT / "tests/fixtures/sces-v1-scope.schema.json"
        return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")),
                                    format_checker=FormatChecker())

    def _uncertain_first_cell(self):
        first = self.part["cells"][0]
        first["outcome"] = "unavailable-after-search"
        first["claims"] = []
        first["reconsider_on"] = ["New original source becomes accessible."]

    def test_valid_scoped_metric_keeps_later_period_unobserved(self):
        domain = ObservationRegistry(self.root)
        claim = json.loads((self.root / "sces/records/claim/metric-1965--1.json").read_text())
        self.assertEqual(claim["scope"], domain.observation_scope(self.observation, self.method))
        self._sces_scope().validate(claim["scope"])
        result = self._validate()
        self.assertTrue(result["valid_shape"])
        self.assertFalse(result["complete_shape"])
        self.assertFalse(result["release_qualified"])
        self.assertGreater(result["missing_supported_obligations"], 0)
        self.assertGreater(result["unsupported_structural_obligations"], 0)
        self.assertEqual(result["cells_by_outcome"],
                         {"established": 1, "unavailable-after-search": 1})

    def test_legacy_underscore_scope_key_and_wrong_domain_method_fail(self):
        path = self.root / "sces/records/claim/metric-1965--1.json"
        claim = json.loads(path.read_text(encoding="utf-8"))
        claim["scope"]["source_frame"] = claim["scope"].pop("source-frame")
        self._write("sces/records/claim/metric-1965--1.json", claim)
        self.assertFalse(self._sces_scope().is_valid(claim["scope"]))
        with self.assertRaisesRegex(CoverageError, "source frame differs"):
            self._validate()
        claim["scope"]["source-frame"] = claim["scope"].pop("source_frame")
        claim["scope"]["method"] = "fixture.method.r2"
        self._write("sces/records/claim/metric-1965--1.json", claim)
        self._sces_scope().validate(claim["scope"])
        with self.assertRaisesRegex(CoverageError, "does not match scoped obligation"):
            self._validate()

    def test_domain_feature_scope_needs_exact_period_and_frame(self):
        self.ontology.terms["features"] = {
            "control.condition": {"planes": ["executable-expression"]}}
        self.ontology.planes = {"executable-expression": {}}
        self.frame.update(family="feature",
                          details={"kind": "feature", "boundary": "1965 feature authority"})
        self.part["key"] = f"entity:{LANGUAGE}:feature:control.condition:executable-expression"
        self.part["scope"] = {"frame": "wave-1965", "edition": "unversioned",
                              "feature": "control.condition", "plane": "executable-expression"}
        feature_ref = {"kind": "claim", "id": "feature-1965", "revision": 1}
        finding = {"schema": "features-v1", "id": FINDING, "subject": LANGUAGE,
                   "edition": "unversioned",
                   "authority": {"source_ref": SOURCE, "document_revision": "1965 manual"},
                   "feature": "control.condition", "plane": "executable-expression",
                   "support": "native", "conditions": [], "source_refs": [SOURCE],
                   "scope": {"source-frame": "wave_1965",
                             "period": "1965.01.01:1965.12.31"},
                   "claim": feature_ref, "limitations": ["Synthetic fixture only"]}
        finding_path = f"registry/features/{FINDING[:2]}/{FINDING}.json"
        self._write(finding_path, finding)
        claim_path = "sces/records/claim/feature-1965--1.json"
        claim = json.loads((self.root / "sces/records/claim/metric-1965--1.json").read_text())
        claim.update(id="feature-1965", predicate="feature-support",
                     statement="The 1965 authority documents synthetic native support.",
                     value=feature_claim_value(finding), category="documented",
                     scope=feature_scope(finding))
        self._write(claim_path, claim)
        self._write("sces/records/disposition/feature-assessment--1.json",
                    {"kind": "disposition", "id": "feature-assessment", "revision": 1,
                     "target": feature_ref, "evidence": "supported",
                     "verification": "independently-reviewed"})
        self._write("sces/publication.json", {"claims": [CLAIM, feature_ref]})
        self.part["cells"][0]["claims"] = [feature_ref]
        self._save_records()
        self.assertEqual(FeatureRegistry(self.root).findings[FINDING], finding)
        self._sces_scope().validate(claim["scope"])
        self.assertTrue(self._validate()["valid_shape"])
        finding["scope"].pop("period")
        self._write(finding_path, finding)
        claim["value"] = feature_claim_value(finding)
        claim["scope"] = feature_scope(finding)
        self._write(claim_path, claim)
        self._sces_scope().validate(claim["scope"])
        with self.assertRaisesRegex(CoverageError, "does not match scoped obligation"):
            self._validate()

    def test_nonmetric_families_accept_only_explicit_scoped_uncertainty(self):
        self._uncertain_first_cell()
        cases = (
            ("feature", f"entity:{LANGUAGE}:feature:feature.one:native",
             {"frame": "wave-1965", "edition": "unversioned",
              "feature": "feature.one", "plane": "native"},
             {"kind": "feature", "boundary": "Unversioned feature authority"}),
            ("history", f"entity:{LANGUAGE}:profile:history",
             {"frame": "wave-1965", "edition": "unversioned"},
             {"kind": "history", "boundary": "Dated historical archive"}),
            ("implementation", f"entity:{LANGUAGE}:profile:implementations",
             {"frame": "wave-1965", "edition": "unversioned",
              "target": "population", "channel": "implementation"},
             {"kind": "implementation", "target": "population",
              "boundary": "Compiler catalog search"}),
        )
        for family, key, scope, details in cases:
            with self.subTest(family=family):
                self.frame.update(family=family, details=details)
                self.part.update(key=key, scope=scope)
                self._save_records()
                result = self._validate()
                self.assertEqual(result["represented_obligations"], 1)
                self.assertEqual(result["cells_by_outcome"],
                                 {"unavailable-after-search": 2})

    def test_exact_census_and_unsupported_family_fail(self):
        self.inventory["expected_obligations"].pop()
        self._write("research/coverage/v1/inventory.json", self.inventory)
        with self.assertRaisesRegex(CoverageError, "expected_obligations differs"):
            self._validate()
        self.part["key"] = f"entity:{LANGUAGE}:profile:origin"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "Unsupported or unexpected"):
            self._validate()

    def test_canonical_paths_and_unlisted_files_fail(self):
        self.part["id"] = "0" * 64
        self._write(self.inventory["partitions"][0], self.part)
        with self.assertRaisesRegex(CoverageError, "Noncanonical partition ID/path"):
            self._validate()
        self._save_records()
        self._write("research/coverage/v1/frames/unlisted.json", self.frame)
        with self.assertRaisesRegex(CoverageError, "Unlisted or missing frames"):
            self._validate()

    def test_one_1965_claim_cannot_cover_the_full_window(self):
        self.frame["span"]["end"] = "2026-12-11"
        self.part["cells"] = self.part["cells"][:1]
        self.part["cells"][0]["end"] = "2026-12-11"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "does not match scoped obligation"):
            self._validate()

    def test_gap_and_missing_wave_are_visible(self):
        self.part["cells"][1]["start"] = "1966-01-02"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "Missing, overlapping"):
            self._validate()
        self.part["cells"][1]["start"] = "1966-01-01"
        self.frame["known_missing_waves"] = [{"start": "1965-06-01", "end": "1965-06-30"}]
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "known missing wave"):
            self._validate()

    def test_conflicting_population_or_method_is_not_merged(self):
        self.part["scope"]["population"] = "different-population"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "denominator/method differs"):
            self._validate()
        self.part["scope"]["population"] = "fixture.population"
        self.part["scope"]["method_revision"] = "survey-v2"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "denominator/method differs"):
            self._validate()
        self.frame["details"]["method_revision"] = "fixture.method.r2"
        self.part["scope"]["method_revision"] = "fixture.method.r2"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "does not match scoped obligation"):
            self._validate()
        self.frame["details"]["method_revision"] = "fixture.method.r1"
        self.part["scope"]["method_revision"] = "fixture.method.r1"
        self.frame["details"]["observation_class"] = "source-reported-estimate"
        self.part["scope"]["observation_class"] = "source-reported-estimate"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "does not match scoped obligation"):
            self._validate()

    def test_false_cutoff_and_spoofed_release_status_fail(self):
        self.inventory["research_cutoff"] = self.inventory["discovery_cutoff"]
        self._write("research/coverage/v1/inventory.json", self.inventory)
        with self.assertRaisesRegex(CoverageError, "Research cutoff"):
            self._validate()
        self.inventory["research_cutoff"] = "2026-12-11"
        self.inventory["release_qualified"] = True
        self._write("research/coverage/v1/inventory.json", self.inventory)
        with self.assertRaisesRegex(CoverageError, "schema rejected"):
            self._validate()

    def test_review_execution_receipt_artifact_and_selection_fail_closed(self):
        pair = self.part["cells"][0]["evidence"]
        pair["review"]["execution"] = pair["search"]["execution"]
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "distinct later execution"):
            self._validate()
        pair["review"]["execution"] = "cell-one-review"
        self._save_records()
        (self.root / pair["search"]["artifact"]["path"]).unlink()
        with self.assertRaisesRegex(CoverageError, "Missing or linked repository file"):
            self._validate()
        target = self.root / pair["search"]["artifact"]["path"]
        target.write_text("changed bytes", encoding="utf-8")
        with self.assertRaisesRegex(CoverageError, "digest differs"):
            self._validate()
        target.write_bytes(b"cell-one search artifact inspected execution\n")
        self._write("sces/publication.json", {"claims": []})
        with self.assertRaisesRegex(CoverageError, "unselected"):
            self._validate()

    def test_same_day_review_must_still_follow_search(self):
        pair = self.part["cells"][0]["evidence"]
        self.assertTrue(self._validate()["valid_shape"])
        pair["review"]["timestamp"] = "2026-12-10T09:59:59Z"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "distinct later execution"):
            self._validate()

    def test_exact_sces_execution_ids_and_retained_trace_paths(self):
        pair = self.part["cells"][0]["evidence"]
        pair["search"]["execution"] = (
            "codex-rollout:01a20696-f359-7191-8126-8be227a898d7:"
            "01a206bb-7bdb-7b40-bd60-eba2a02bb9b9")
        pair["review"]["execution"] = (
            "codex-rollout:01a206b4-268d-7d40-af53-ef24e6b5e199:"
            "01a206bc-faff-7c63-8839-e75fc2575841")
        artifact = pair["search"]["artifact"]
        original = self.root / artifact["path"]
        retained = self.root / "sces/artifacts/retained-search.jsonl"
        retained.parent.mkdir(parents=True, exist_ok=True)
        retained.write_bytes(original.read_bytes())
        artifact["path"] = "sces/artifacts/retained-search.jsonl"
        self._save_records()
        self.assertTrue(self._validate()["valid_shape"])
        artifact["path"] = "sces/records/source/forged.json"
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "schema rejected"):
            self._validate()

    def test_feature_cannot_omit_admitted_later_edition(self):
        self.index.entities[EDITION_1] = {"id": EDITION_1, "kind": "edition",
                                          "relations": [{"type": "edition-of", "target": {"id": LANGUAGE}}]}
        self.index.entities[EDITION_2] = {"id": EDITION_2, "kind": "edition",
                                          "relations": [{"type": "edition-of", "target": {"id": LANGUAGE}}]}
        self.frame.update(family="feature", edition=EDITION_1,
                          details={"kind": "feature", "boundary": "Edition 1965 specification"})
        self.part["key"] = f"entity:{LANGUAGE}:feature:feature.one:native"
        self.part["scope"] = {"frame": "wave-1965", "edition": EDITION_1,
                              "feature": "feature.one", "plane": "native"}
        self._uncertain_first_cell()
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "omits an admitted edition"):
            self._validate()

    def test_one_compiler_cannot_replace_implementation_population_search(self):
        self.index.entities[IMPLEMENTATION] = {"id": IMPLEMENTATION,
                                               "kind": "implementation", "relations": []}
        self.index.entities[LANGUAGE]["relations"] = [
            {"type": "implemented-by", "target": {"id": IMPLEMENTATION}}]
        self.frame.update(family="implementation",
                          details={"kind": "implementation", "target": IMPLEMENTATION,
                                   "boundary": "Named compiler edition"})
        self.part["key"] = f"entity:{LANGUAGE}:profile:implementations"
        self.part["scope"] = {"frame": "wave-1965", "edition": "unversioned",
                              "target": IMPLEMENTATION, "channel": "implementation"}
        self._uncertain_first_cell()
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "population search"):
            self._validate()

    def test_history_event_cannot_cover_unreviewed_intervening_period(self):
        self.frame.update(family="history", span={"start": "1965-01-01", "end": "2026-12-11"},
                          details={"kind": "history", "boundary": "Dated historical archive"})
        self.part["key"] = f"entity:{LANGUAGE}:profile:history"
        self.part["scope"] = {"frame": "wave-1965", "edition": "unversioned"}
        self.part["cells"] = self.part["cells"][:1]
        self.part["cells"][0]["end"] = "2026-12-11"
        claim_path = self.root / "sces/records/claim/metric-1965--1.json"
        claim = json.loads(claim_path.read_text(encoding="utf-8"))
        claim["predicate"] = "language-history"
        claim["scope"]["dimension"] = "history"
        self._write("sces/records/claim/metric-1965--1.json", claim)
        self._save_records()
        with self.assertRaisesRegex(CoverageError, "does not match scoped obligation"):
            self._validate()


if __name__ == "__main__":
    unittest.main()
