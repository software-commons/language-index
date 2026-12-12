"""Measurement contract tests with synthetic records only."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from index import encode, git_blob_id
from observations import ObservationError, ObservationRegistry, claim_value
from tests.test_ontology import fixture as ontology_fixture, write


SUBJECT = "10000000000000000000000000000000"
OBSERVATION = "30000000000000000000000000000000"


class ObservationContract(unittest.TestCase):
    def setUp(self):
        fixture_root = ROOT / "build" / "test-temporary"
        fixture_root.mkdir(parents=True, exist_ok=True)
        self.root = fixture_root / uuid4().hex
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root) if
                        self.root.resolve().is_relative_to(fixture_root.resolve()) else None)
        schema_path = self.root / "schemas/domain/observations-v1.schema.json"
        schema_path.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "schemas/domain/observations-v1.schema.json", schema_path)
        shutil.copyfile(ROOT / "schemas/domain/ontology-v1.schema.json",
                        schema_path.parent / "ontology-v1.schema.json")
        ontology_fixture(self.root)
        write(self.root, f"registry/entities/{SUBJECT[:2]}/{SUBJECT}.json", {
            "id": SUBJECT, "kind": "language", "name": "Synthetic Alpha", "state": "active",
            "aliases": [], "relations": [],
            "identity_claim": {"kind": "claim", "id": "synthetic-identity", "revision": 1}})
        self.source = {"kind": "source", "id": "fixture-source", "revision": 1}
        write(self.root, "sces/records/source/fixture-source--1.json", self.source)
        self.claim = {"kind": "claim", "id": "synthetic-observation", "revision": 1}
        write(self.root, "sces/records/claim/synthetic-observation--1.json", self.claim)
        self.method = {
            "schema": "observations-v1", "record_type": "method", "id": "fixture.method",
            "revision": 1, "kind": "source-reported", "title": "Synthetic reported count",
            "corpus": "Synthetic corpus", "population": "fixture.population", "unit": "repositories",
            "denominator": "All eligible fixture repositories", "classifier": "Synthetic classifier",
            "filters": [], "algorithm": "Read the synthetic count", "source_refs": [self.source],
            "scope": {"corpus": "fixture", "classifier": "fixture"}, "limitations": ["Fixture only"]}
        write(self.root, "research/methods/fixture.method--1.json", self.method)
        self.observation = {
            "schema": "observations-v1", "record_type": "observation", "id": OBSERVATION,
            "subject": SUBJECT, "metric": "repositories.active",
            "method": {"id": "fixture.method", "revision": 1},
            "period": {"precision": "year", "start": "2026-01-01", "end": "2026-12-31"},
            "geography": "fixture.region", "population": "fixture.population",
            "value": "12", "unit": "repositories", "denominator": "100",
            "uncertainty": {"kind": "not-reported"},
            "observation_class": "source-reported-observation", "source_refs": [self.source],
            "input_observations": [], "scope": {}, "claim": self.claim,
            "limitations": ["Synthetic fixture only"]}
        self.path = write(self.root, f"registry/observations/{OBSERVATION[:2]}/{OBSERVATION}.json",
                          self.observation)

    def test_valid_observation_is_read_only(self):
        before = {path.relative_to(self.root): path.read_bytes() for path in self.root.rglob("*.json")}
        registry = ObservationRegistry(self.root)
        self.assertEqual(set(registry.observations), {OBSERVATION})
        self.assertEqual(before, {path.relative_to(self.root): path.read_bytes()
                                  for path in self.root.rglob("*.json")})

    def test_observation_accepts_hyphenated_ontology_metric_and_industry_ids(self):
        metric_id = "developers.active-survey-respondents"
        industry_id = "financial-services.banking"
        metric_path = self.root / "ontology/v1/metrics/repositories.active.json"
        metric = json.loads(metric_path.read_text(encoding="utf-8"))
        metric.update(id=metric_id, family="developers", unit="persons",
                      counted_object="Survey respondent")
        write(self.root, f"ontology/v1/metrics/{metric_id}.json", metric)
        industry = {"version": "ontology-v1", "kind": "industry", "id": industry_id,
                    "label": "Banking", "definition": "Banking industry."}
        write(self.root, f"ontology/v1/industries/{industry_id}.json", industry)
        method = deepcopy(self.method)
        method["unit"] = "persons"
        write(self.root, "research/methods/fixture.method--1.json", method)
        row = deepcopy(self.observation)
        row.update(metric=metric_id, industry=industry_id, unit="persons")
        self.path.write_bytes(encode(row))
        self.assertIn(OBSERVATION, ObservationRegistry(self.root).observations)

    def test_wrong_unit_or_missing_denominator_is_rejected(self):
        row = deepcopy(self.observation)
        row["unit"] = "persons"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "Metric unit mismatch"):
            ObservationRegistry(self.root)
        del row["denominator"]
        row["unit"] = "repositories"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "Required denominator absent"):
            ObservationRegistry(self.root)

    def test_method_scope_and_period_are_checked(self):
        row = deepcopy(self.observation)
        row["period"] = {"precision": "year", "start": "2026-12-31",
                         "end": "2026-01-01"}
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "Reversed observation period"):
            ObservationRegistry(self.root)
        self.path.write_bytes(encode(self.observation))
        method = deepcopy(self.method)
        method["scope"].pop("classifier")
        write(self.root, "research/methods/fixture.method--1.json", method)
        with self.assertRaisesRegex(ObservationError, "Metric-required scope absent"):
            ObservationRegistry(self.root)

    def test_period_precision_uses_complete_calendar_buckets(self):
        row = deepcopy(self.observation)
        row["period"]["end"] = "2026-12-30"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "whole-year bucket"):
            ObservationRegistry(self.root)
        row["period"] = {"precision": "month", "start": "2024-02-01",
                         "end": "2024-02-29"}
        self.path.write_bytes(encode(row))
        registry = ObservationRegistry(self.root)
        self.assertEqual(registry.observation_scope(row, self.method)["period"],
                         "month:2024.02.01:2024.02.29")
        row["period"]["end"] = "2024-02-28"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "whole-month bucket"):
            ObservationRegistry(self.root)
        row["period"] = {"precision": "day", "start": "2026-12-12",
                         "end": "2026-12-12"}
        self.path.write_bytes(encode(row))
        self.assertIn(OBSERVATION, ObservationRegistry(self.root).observations)

    def freeze(self):
        frozen = {}
        for directory in ("schemas/domain", "registry/observations", "research/methods",
                          "ontology/v1/metrics", "ontology/v1/industries"):
            frozen[directory] = {
                path.relative_to(self.root).as_posix(): git_blob_id(path.read_bytes())
                for path in (self.root / directory).rglob("*.json")}
        for method_path in (self.root / "research/methods").glob("*.json"):
            method = json.loads(method_path.read_bytes())
            if "code_path" in method:
                code_name = method["code_path"]
                code_path = self.root / code_name
                frozen[code_name] = {code_name: git_blob_id(code_path.read_bytes())}
        patcher = patch("observations.git_blobs",
                        side_effect=lambda root, commit, directory: frozen[directory])
        patcher.start()
        self.addCleanup(patcher.stop)
        return "a" * 40

    def test_empty_selection_cannot_export_a_qualified_observation_release(self):
        registry = ObservationRegistry(self.root)
        registry.index = SimpleNamespace(qualified=lambda policy:
                                         ({"release": "old-release", "source_commit": "a" * 40}, {}))
        with self.assertRaisesRegex(ObservationError, "No selected observations"):
            registry.export(None)

    def test_selected_empirical_claim_needs_exactly_one_observation(self):
        registry = ObservationRegistry(self.root)
        claims = self.selected_payload(registry, self.observation)
        report = {"source_commit": "a" * 40}
        registry.observations = {}
        with self.assertRaisesRegex(ObservationError, "exactly one domain observation"):
            registry.selected(report, claims)
        self.assertEqual(registry.selected(report, {
            ("other-claim", 1): {"claim": {"predicate": "language-history"}}}), [])

        duplicate = deepcopy(self.observation)
        duplicate["id"] = "40000000000000000000000000000000"
        write(self.root, f"registry/observations/{duplicate['id'][:2]}/{duplicate['id']}.json",
              duplicate)
        registry = ObservationRegistry(self.root)
        with self.assertRaisesRegex(ObservationError, "exactly one domain observation"):
            registry.selected(report, claims)

    def test_policy_validation_uses_selected_binding_without_export(self):
        commit = self.freeze()
        registry = ObservationRegistry(self.root)
        claims = self.selected_payload(registry, self.observation)
        registry.index = SimpleNamespace(qualified=lambda policy:
                                         ({"source_commit": commit}, claims))
        self.assertEqual(registry.validate_active_selection(None), 1)
        claims[("synthetic-observation", 1)]["claim"]["value"] = "wrong"
        with self.assertRaisesRegex(ObservationError, "claim mismatch"):
            registry.validate_active_selection(None)

    def test_selected_observation_requires_frozen_domain_schemas(self):
        commit = self.freeze()
        registry = ObservationRegistry(self.root)
        claims = self.selected_payload(registry, self.observation)
        report = {"source_commit": commit}
        self.assertEqual(len(registry.selected(report, claims)), 1)
        for schema_name in ("observations-v1.schema.json", "ontology-v1.schema.json"):
            with self.subTest(schema=schema_name):
                path = self.root / "schemas/domain" / schema_name
                original = path.read_bytes()
                try:
                    path.write_bytes(original + b"\n")
                    with self.assertRaisesRegex(ObservationError,
                                                "schema differs from frozen source"):
                        registry.selected(report, claims)
                finally:
                    path.write_bytes(original)

    def selected_payload(self, registry, *rows):
        claims = {}
        for row in rows:
            method = registry.methods[(row["method"]["id"], row["method"]["revision"])]
            scope = registry.observation_scope(row, method)
            source_deps = [{"basis": ref, "relation": "support"} for ref in row["source_refs"]]
            claims[(row["claim"]["id"], row["claim"]["revision"])] = {
                "claim": {"subject": "e-" + row["subject"],
                          "predicate": "empirical-observation", "value": claim_value(row),
                          "scope": scope},
                "dependencies": source_deps,
            }
        return claims

    def test_selected_export_freezes_method_and_all_scope_dimensions(self):
        row = deepcopy(self.observation)
        row["industry"] = "technology"
        industry_path = self.root / "ontology/v1/industries/technology.json"
        industry = json.loads(industry_path.read_bytes())
        industry["parent"] = "services"
        industry_path.write_bytes(encode(industry))
        write(self.root, "ontology/v1/industries/services.json", {
            "version": "ontology-v1", "kind": "industry", "id": "services",
            "label": "Services", "definition": "Synthetic parent industry."})
        self.path.write_bytes(encode(row))
        commit = self.freeze()
        registry = ObservationRegistry(self.root)
        claims = self.selected_payload(registry, row)
        report = {"source_commit": commit}
        self.assertEqual(registry.selected(report, claims), [row])
        claim = next(iter(claims.values()))["claim"]
        claim["scope"]["period"] = "day:2026.01.01:2026.12.31"
        with self.assertRaisesRegex(ObservationError, "scope mismatch"):
            registry.selected(report, claims)
        claim["scope"]["period"] = "year:2026.01.01:2026.12.31"
        claim["scope"].pop("industry")
        with self.assertRaisesRegex(ObservationError, "scope mismatch"):
            registry.selected(report, claims)
        claim["scope"]["industry"] = "technology"
        claim["scope"].pop("classifier")
        with self.assertRaisesRegex(ObservationError, "scope mismatch"):
            registry.selected(report, claims)
        claim["scope"]["classifier"] = "fixture"
        claim["scope"]["surplus"] = "unreviewed"
        with self.assertRaisesRegex(ObservationError, "scope mismatch"):
            registry.selected(report, claims)
        del claim["scope"]["surplus"]
        method = deepcopy(self.method)
        method["algorithm"] = "Changed after the frozen source commit"
        write(self.root, "research/methods/fixture.method--1.json", method)
        with self.assertRaisesRegex(ObservationError, "method differs from frozen source"):
            ObservationRegistry(self.root).selected(report, claims)
        write(self.root, "research/methods/fixture.method--1.json", self.method)
        metric_path = self.root / "ontology/v1/metrics/repositories.active.json"
        original_metric = metric_path.read_bytes()
        metric = __import__("json").loads(original_metric)
        metric["definition"] = "Changed after the frozen source commit"
        metric_path.write_bytes(encode(metric))
        with self.assertRaisesRegex(ObservationError, "metric definition differs"):
            ObservationRegistry(self.root).selected(report, claims)
        metric_path.write_bytes(original_metric)
        industry_path = self.root / "ontology/v1/industries/technology.json"
        original_industry = industry_path.read_bytes()
        industry = json.loads(original_industry)
        industry["label"] = "Changed industry label"
        industry_path.write_bytes(encode(industry))
        with self.assertRaisesRegex(ObservationError, "industry definition differs"):
            ObservationRegistry(self.root).selected(report, claims)
        industry_path.write_bytes(original_industry)
        parent_path = self.root / "ontology/v1/industries/services.json"
        parent = json.loads(parent_path.read_bytes())
        parent["label"] = "Changed parent label"
        parent_path.write_bytes(encode(parent))
        with self.assertRaisesRegex(ObservationError, "industry definition differs"):
            ObservationRegistry(self.root).selected(report, claims)

    def test_selected_method_sources_must_be_claim_dependencies(self):
        extra = {"kind": "source", "id": "method-background", "revision": 1}
        write(self.root, "sces/records/source/method-background--1.json", extra)
        method = deepcopy(self.method)
        method["source_refs"].append(extra)
        write(self.root, "research/methods/fixture.method--1.json", method)
        commit = self.freeze()
        registry = ObservationRegistry(self.root)
        claims = self.selected_payload(registry, self.observation)
        with self.assertRaisesRegex(ObservationError, "method source dependency"):
            registry.selected({"source_commit": commit}, claims)
        claims[("synthetic-observation", 1)]["dependencies"].append(
            {"basis": extra, "relation": "support"})
        self.assertEqual(len(registry.selected({"source_commit": commit}, claims)), 1)
        claims[("synthetic-observation", 1)]["dependencies"][0]["relation"] = "context"
        with self.assertRaisesRegex(ObservationError, "exact source dependency"):
            registry.selected({"source_commit": commit}, claims)
        claims[("synthetic-observation", 1)]["dependencies"][0]["relation"] = "support"
        claims[("synthetic-observation", 1)]["dependencies"][1]["relation"] = "context"
        with self.assertRaisesRegex(ObservationError, "method source dependency"):
            registry.selected({"source_commit": commit}, claims)

    def test_scope_collision_and_cooccurrence_identity_are_rejected(self):
        row = deepcopy(self.observation)
        row["scope"] = {"corpus": "overridden"}
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "scope conflicts"):
            ObservationRegistry(self.root)
        second = "20000000000000000000000000000000"
        write(self.root, f"registry/entities/{second[:2]}/{second}.json", {
            "id": second, "kind": "language", "name": "Synthetic Beta", "state": "active",
            "aliases": [], "relations": [], "identity_claim":
            {"kind": "claim", "id": "synthetic-beta-identity", "revision": 1}})
        write(self.root, "ontology/v1/metrics/cooccurrence.repositories.json", {
            "version": "ontology-v1", "kind": "metric", "id": "cooccurrence.repositories",
            "label": "Paired repositories", "definition": "Repositories with both languages.",
            "family": "cooccurrence", "unit": "repositories", "counted_object": "Repository",
            "denominator": "Eligible repositories", "denominator_required": True,
            "required_scope": ["period", "language-pair", "corpus"],
            "comparability": "Same corpus and classifier."})
        row["scope"] = {}
        row["metric"] = "cooccurrence.repositories"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(ObservationError, "second language"):
            ObservationRegistry(self.root)
        row["co_subject"] = second
        self.path.write_bytes(encode(row))
        registry = ObservationRegistry(self.root)
        self.assertEqual(registry.observation_scope(row, self.method)["language-pair"],
                         ".".join(sorted((SUBJECT, second))))

    def test_derived_inputs_need_selected_claim_premises(self):
        derived_id = "50000000000000000000000000000000"
        code = b"# Synthetic method code; never executed by validation.\n"
        code_path = self.root / "research/measurement-code/derive.py"
        code_path.parent.mkdir(parents=True)
        code_path.write_bytes(code)
        method = deepcopy(self.method)
        method["id"] = "fixture.derived"
        method["kind"] = "derived"
        method["code_revision"] = "a" * 40
        method["code_path"] = "research/measurement-code/derive.py"
        method["code_sha256"] = sha256(code).hexdigest()
        git_patcher = patch("observations.git", side_effect=lambda root, *args:
                            b"commit\n" if args[:2] == ("cat-file", "-t") else code)
        git_patcher.start()
        self.addCleanup(git_patcher.stop)
        write(self.root, "research/methods/fixture.derived--1.json", method)
        derived = deepcopy(self.observation)
        derived["id"] = derived_id
        derived["method"] = {"id": "fixture.derived", "revision": 1}
        derived["observation_class"] = "derived-estimate"
        derived["input_observations"] = [OBSERVATION]
        derived["claim"] = {"kind": "claim", "id": "synthetic-derived", "revision": 1}
        write(self.root, "sces/records/claim/synthetic-derived--1.json", derived["claim"])
        write(self.root, f"registry/observations/{derived_id[:2]}/{derived_id}.json", derived)
        commit = self.freeze()
        registry = ObservationRegistry(self.root)
        claims = self.selected_payload(registry, self.observation, derived)
        with self.assertRaisesRegex(ObservationError, "selected premise dependency"):
            registry.selected({"source_commit": commit}, claims)
        claims[("synthetic-derived", 1)]["dependencies"].append(
            {"basis": self.claim, "relation": "premise"})
        self.assertEqual(len(registry.selected({"source_commit": commit}, claims)), 2)
        code_path.write_bytes(b"changed after the frozen source commit\n")
        with self.assertRaisesRegex(ObservationError, "derived code differs from frozen source"):
            registry.selected({"source_commit": commit}, claims)
        code_path.write_bytes(code)
        del claims[("synthetic-observation", 1)]
        with self.assertRaisesRegex(ObservationError, "selected premise dependency"):
            registry.selected({"source_commit": commit}, claims)

    def test_derived_code_requires_safe_exact_file_and_commit(self):
        code = b"# Harmless derivation fixture\n"
        path = self.root / "research/measurement-code/derive.py"
        path.parent.mkdir(parents=True)
        path.write_bytes(code)
        method = deepcopy(self.method)
        method.update({"id": "fixture.derived", "kind": "derived",
                       "code_revision": "a" * 40,
                       "code_path": "research/measurement-code/derive.py",
                       "code_sha256": sha256(code).hexdigest()})
        method_path = "research/methods/fixture.derived--1.json"
        write(self.root, method_path, method)
        with patch("observations.git", side_effect=lambda root, *args: b"blob\n"):
            with self.assertRaisesRegex(ObservationError, "not a commit"):
                ObservationRegistry(self.root)
        with patch("observations.git", side_effect=lambda root, *args:
                   b"commit\n" if args[:2] == ("cat-file", "-t") else code):
            self.assertIn(("fixture.derived", 1), ObservationRegistry(self.root).methods)
            path.write_bytes(b"changed after digest\n")
            with self.assertRaisesRegex(ObservationError, "code bytes differ"):
                ObservationRegistry(self.root)
            path.write_bytes(code)
            method["code_path"] = "research/../outside.py"
            write(self.root, method_path, method)
            with self.assertRaisesRegex(ObservationError, "Invalid method"):
                ObservationRegistry(self.root)


if __name__ == "__main__":
    unittest.main()
