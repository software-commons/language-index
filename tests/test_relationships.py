"""Commercial relationship contract tests with synthetic identities and sources."""

from copy import deepcopy
from pathlib import Path
import re
import shutil
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from index import encode, frozen_value, git_blob_id
from relationships import (RelationshipError, RelationshipRegistry, claim_value,
                           expected_scope)
from tests.test_ontology import fixture as ontology_fixture, write


LANGUAGE = "10000000000000000000000000000000"
IMPLEMENTATION = "20000000000000000000000000000000"
PRODUCT_RELATION = "30000000000000000000000000000000"
UTILIZATION_RELATION = "40000000000000000000000000000000"
APPLICATION_RELATION = "50000000000000000000000000000000"
ECOSYSTEM_RELATION = "60000000000000000000000000000000"
REVISION = "a" * 40


class RelationshipContract(unittest.TestCase):
    def setUp(self):
        temporary = ROOT / "build" / "test-temporary"
        temporary.mkdir(parents=True, exist_ok=True)
        self.root = temporary / uuid4().hex
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root) if
                        self.root.resolve().is_relative_to(temporary.resolve()) else None)
        schema = self.root / "schemas/domain/relationships-v1.schema.json"
        schema.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "schemas/domain/relationships-v1.schema.json", schema)
        ontology_fixture(self.root)
        write(self.root, "ontology/v1/applications/data-processing.json", {
            "version": "ontology-v1", "kind": "application", "id": "data-processing",
            "label": "Data processing", "definition": "Synthetic data processing task.",
            "parent": "computing"})
        write(self.root, "ontology/v1/industries/financial-services.json", {
            "version": "ontology-v1", "kind": "industry", "id": "financial-services",
            "label": "Financial services", "definition": "Synthetic industry term.",
            "parent": "technology"})
        self.cross_ref = {"kind": "claim", "id": "synthetic-cross-index", "revision": 1}
        self.external = {"index": "software-commons/product-index", "id": "product-7",
                         "revision": REVISION}
        language = {"id": LANGUAGE, "kind": "language", "name": "Synthetic Alpha",
                    "state": "active", "aliases": [],
                    "identity_claim": {"kind": "claim", "id": "synthetic-identity", "revision": 1},
                    "relations": [{"type": "external", "target": self.external,
                                   "claim": self.cross_ref}]}
        write(self.root, f"registry/entities/{LANGUAGE[:2]}/{LANGUAGE}.json", language)
        write(self.root, f"registry/entities/{IMPLEMENTATION[:2]}/{IMPLEMENTATION}.json", {
            "id": IMPLEMENTATION, "kind": "implementation", "name": "Synthetic Runner",
            "state": "active", "aliases": [], "relations": [],
            "identity_claim": {"kind": "claim", "id": "synthetic-runner-identity", "revision": 1}})
        self.source = {"kind": "source", "id": "fixture-source", "revision": 1}
        write(self.root, "sces/records/source/fixture-source--1.json",
              {**self.source, "captured_sha256": "b" * 64})
        write(self.root, "sces/records/claim/synthetic-cross-index--1.json", self.cross_ref)
        period = {"start": "2026-01-01", "end": "2026-12-31",
                  "precision": "year", "basis": "documented-interval"}
        snapshot = {"start": "2026-12-01", "end": "2026-12-01",
                    "precision": "day", "basis": "source-snapshot"}
        product_target = {"status": "qualified", "kind": "product", **self.external,
                          "qualification": {"release": "synthetic-v1",
                                            "report_sha256": "b" * 64,
                                            "source_ref": self.source},
                          "cross_index_claim": self.cross_ref}
        provisional_actor = {"status": "provisional", "kind": "organization",
                             "index": "software-commons/organization-index",
                             "locator": "https://example.invalid/synthetic-actor",
                             "label": "Synthetic actor"}
        self.rows = [
            {"schema": "relationships-v1", "id": PRODUCT_RELATION, "subject": LANGUAGE,
             "kind": "commercial-implementation", "role": "implements-language",
             "period": period, "target": product_target, "implementation": IMPLEMENTATION,
             "commercial_context": "Synthetic product context.",
             "source_refs": [self.source], "limitations": ["Fixture only."],
             "claim": {"kind": "claim", "id": "synthetic-implementation", "revision": 1}},
            {"schema": "relationships-v1", "id": UTILIZATION_RELATION, "subject": LANGUAGE,
             "kind": "commercial-utilization", "role": "configures-system",
             "period": snapshot, "target": provisional_actor,
             "application": "data-processing", "industry": "financial-services",
             "commercial_context": "Synthetic commercial system context.",
             "source_refs": [self.source], "limitations": [],
             "claim": {"kind": "claim", "id": "synthetic-utilization", "revision": 1}},
            {"schema": "relationships-v1", "id": APPLICATION_RELATION, "subject": LANGUAGE,
             "kind": "documented-application", "role": "used-for", "period": snapshot,
             "application": "data-processing", "source_refs": [self.source],
             "limitations": [],
             "claim": {"kind": "claim", "id": "synthetic-application", "revision": 1}},
            {"schema": "relationships-v1", "id": ECOSYSTEM_RELATION, "subject": LANGUAGE,
             "kind": "ecosystem-support", "role": "runtime", "period": snapshot,
             "target": {"status": "local", "kind": "implementation", "id": IMPLEMENTATION},
             "artifact_version": "v1.2-beta", "source_refs": [self.source],
             "limitations": [],
             "claim": {"kind": "claim", "id": "synthetic-ecosystem", "revision": 1}}
        ]
        for row in self.rows:
            identifier = row["id"]
            write(self.root, f"registry/relationships/{identifier[:2]}/{identifier}.json", row)
            ref = row["claim"]
            write(self.root, f"sces/records/claim/{ref['id']}--1.json", ref)

    def selected_claims(self):
        claims = {}
        for row in self.rows:
            ref = row["claim"]
            claims[(ref["id"], ref["revision"])] = {
                "claim": {"subject": "e-" + LANGUAGE, "predicate": row["kind"],
                          "value": claim_value(row), "scope": expected_scope(row)},
                "dependencies": [{"basis": self.source}]}
        claims[(self.cross_ref["id"], 1)] = {
            "claim": {"subject": "e-" + LANGUAGE,
                      "predicate": "cross-index-relationship",
                      "value": "external:" + frozen_value(self.external),
                      "scope": {"target-revision": REVISION}},
            "dependencies": [{"basis": self.source}]}
        return claims

    def frozen(self):
        files = [self.root / "registry/relationships" / row["id"][:2] /
                 f"{row['id']}.json" for row in self.rows]
        files.extend(self.root / "schemas/domain" / schema_name
                     for schema_name in ("relationships-v1.schema.json",
                                         "ontology-v1.schema.json"))
        for plural in ("applications", "industries"):
            files.extend((self.root / "ontology/v1" / plural).glob("*.json"))
        return {path.relative_to(self.root).as_posix(): git_blob_id(path.read_bytes())
                for path in files}

    def test_empty_or_provisional_only_selection_cannot_export_canonical_release(self):
        registry = RelationshipRegistry(self.root)
        report = {"release": "old-release", "source_commit": REVISION}
        registry.index = SimpleNamespace(qualified=lambda policy: (report, {}))
        with self.assertRaisesRegex(RelationshipError, "No canonical selected relationships"):
            registry.export(None)
        provisional_ref = self.rows[1]["claim"]
        provisional_key = (provisional_ref["id"], provisional_ref["revision"])
        claims = self.selected_claims()
        registry.index = SimpleNamespace(qualified=lambda policy:
                                         (report, {provisional_key: claims[provisional_key]}))
        with patch("relationships.git_blobs", return_value=self.frozen()):
            with self.assertRaisesRegex(RelationshipError,
                                        "No canonical selected relationships"):
                registry.export(None)

    def test_selected_relationship_requires_frozen_domain_schemas(self):
        frozen = self.frozen()
        registry = RelationshipRegistry(self.root)
        claims = self.selected_claims()
        report = {"source_commit": REVISION}
        with patch("relationships.git_blobs", return_value=frozen):
            self.assertEqual(len(registry.selected(report, claims)[0]), 3)
            for schema_name in ("relationships-v1.schema.json", "ontology-v1.schema.json"):
                with self.subTest(schema=schema_name):
                    path = self.root / "schemas/domain" / schema_name
                    original = path.read_bytes()
                    try:
                        path.write_bytes(original + b"\n")
                        with self.assertRaisesRegex(RelationshipError,
                                                    "schema differs from frozen source"):
                            registry.selected(report, claims)
                    finally:
                        path.write_bytes(original)

    def test_all_four_kinds_validate_without_writing(self):
        before = {path.relative_to(self.root): path.read_bytes()
                  for path in self.root.rglob("*.json")}
        registry = RelationshipRegistry(self.root)
        self.assertEqual(len(registry.relationships), 4)
        self.assertEqual(before, {path.relative_to(self.root): path.read_bytes()
                                  for path in self.root.rglob("*.json")})

    def test_empty_registry_does_not_load_index_or_ontology(self):
        empty = self.root / "empty"
        schema = empty / "schemas/domain/relationships-v1.schema.json"
        schema.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "schemas/domain/relationships-v1.schema.json", schema)
        registry = RelationshipRegistry(empty)
        self.assertEqual(registry.relationships, {})
        self.assertIsNone(registry.index)
        self.assertIsNone(registry.ontology)

    def test_selected_projection_separates_provisional_target(self):
        registry = RelationshipRegistry(self.root)
        with patch("relationships.git_blobs", return_value=self.frozen()):
            selected, provisional = registry.selected({"source_commit": REVISION},
                                                       self.selected_claims())
        self.assertEqual({row["id"] for row in selected},
                         {PRODUCT_RELATION, APPLICATION_RELATION, ECOSYSTEM_RELATION})
        self.assertEqual([row["id"] for row in provisional], [UTILIZATION_RELATION])
        self.assertNotIn("id", provisional[0]["target"])
        for row in self.rows:
            self.assertTrue(all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+:-]*", value)
                                for value in expected_scope(row).values()))
        self.assertEqual(expected_scope(self.rows[1])["application"], "data_processing")
        self.assertEqual(expected_scope(self.rows[1])["role"], "configures_system")
        self.assertEqual(expected_scope(self.rows[1])["industry"], "financial_services")
        self.assertEqual(expected_scope(self.rows[0])["period-precision"], "year")

    def test_cross_index_selection_and_exact_value_are_required(self):
        registry = RelationshipRegistry(self.root)
        claims = self.selected_claims()
        del claims[(self.cross_ref["id"], 1)]
        with patch("relationships.git_blobs", return_value=self.frozen()):
            with self.assertRaisesRegex(RelationshipError, "cross-index claim is not selected"):
                registry.selected({"source_commit": REVISION}, claims)
        claims = self.selected_claims()
        claims[(self.rows[0]["claim"]["id"], 1)]["claim"]["value"] = "unbound"
        with patch("relationships.git_blobs", return_value=self.frozen()):
            with self.assertRaisesRegex(RelationshipError, "claim mismatch"):
                registry.selected({"source_commit": REVISION}, claims)

    def test_scope_encoding_and_source_dependencies_are_required(self):
        registry = RelationshipRegistry(self.root)
        claims = self.selected_claims()
        claims[(self.rows[1]["claim"]["id"], 1)]["claim"]["scope"]["application"] = "data-processing"
        with patch("relationships.git_blobs", return_value=self.frozen()):
            with self.assertRaisesRegex(RelationshipError, "scope mismatch"):
                registry.selected({"source_commit": REVISION}, claims)
        claims = self.selected_claims()
        claims[(self.rows[2]["claim"]["id"], 1)]["dependencies"] = []
        with patch("relationships.git_blobs", return_value=self.frozen()):
            with self.assertRaisesRegex(RelationshipError, "omits exact source dependency"):
                registry.selected({"source_commit": REVISION}, claims)

    def test_provisional_target_cannot_claim_external_identity_and_qualified_needs_proof(self):
        provisional = deepcopy(self.rows[1])
        provisional["target"]["id"] = "unqualified-product-id"
        write(self.root, f"registry/relationships/{provisional['id'][:2]}/{provisional['id']}.json",
              provisional)
        with self.assertRaisesRegex(RelationshipError, "Invalid relationship"):
            RelationshipRegistry(self.root)
        write(self.root, f"registry/relationships/{provisional['id'][:2]}/{provisional['id']}.json",
              self.rows[1])
        qualified = deepcopy(self.rows[0])
        del qualified["target"]["qualification"]
        write(self.root, f"registry/relationships/{qualified['id'][:2]}/{qualified['id']}.json",
              qualified)
        with self.assertRaisesRegex(RelationshipError, "Invalid relationship"):
            RelationshipRegistry(self.root)
        qualified = deepcopy(self.rows[0])
        qualified["target"]["qualification"]["report_sha256"] = "c" * 64
        write(self.root, f"registry/relationships/{qualified['id'][:2]}/{qualified['id']}.json",
              qualified)
        with self.assertRaisesRegex(RelationshipError, "report digest mismatch"):
            RelationshipRegistry(self.root)

    def test_period_target_and_frozen_bytes_are_checked(self):
        row = deepcopy(self.rows[1])
        row["period"] = {"start": "2026-12-31", "end": "2026-01-01",
                         "precision": "day", "basis": "documented-interval"}
        write(self.root, f"registry/relationships/{row['id'][:2]}/{row['id']}.json", row)
        with self.assertRaisesRegex(RelationshipError, "Reversed relationship period"):
            RelationshipRegistry(self.root)
        write(self.root, f"registry/relationships/{row['id'][:2]}/{row['id']}.json", self.rows[1])
        language = deepcopy(__import__("json").loads(
            (self.root / f"registry/entities/{LANGUAGE[:2]}/{LANGUAGE}.json").read_text(encoding="utf-8")))
        language["relations"] = []
        write(self.root, f"registry/entities/{LANGUAGE[:2]}/{LANGUAGE}.json", language)
        with self.assertRaisesRegex(RelationshipError, "lacks entity cross-index binding"):
            RelationshipRegistry(self.root)
        language["relations"] = [{"type": "external", "target": self.external,
                                  "claim": self.cross_ref}]
        write(self.root, f"registry/entities/{LANGUAGE[:2]}/{LANGUAGE}.json", language)
        registry = RelationshipRegistry(self.root)
        frozen = self.frozen()
        frozen[f"registry/relationships/{PRODUCT_RELATION[:2]}/{PRODUCT_RELATION}.json"] = "0" * 40
        with patch("relationships.git_blobs", return_value=frozen):
            with self.assertRaisesRegex(RelationshipError, "differs from frozen source"):
                registry.selected({"source_commit": REVISION}, self.selected_claims())

    def test_precision_buckets_and_snapshot_boundary(self):
        row = deepcopy(self.rows[2])
        path = f"registry/relationships/{row['id'][:2]}/{row['id']}.json"
        valid_points = (
            ("year", "2026-01-01", "2026-12-31"),
            ("month", "2024-02-01", "2024-02-29"),
            ("day", "2026-12-12", "2026-12-12"),
        )
        for precision, start, end in valid_points:
            with self.subTest(precision=precision):
                row["period"] = {"start": start, "end": end,
                                 "precision": precision, "basis": "documented-point"}
                write(self.root, path, row)
                self.assertEqual(len(RelationshipRegistry(self.root).relationships), 4)
        invalid_periods = (
            ({"start": "2026-01-02", "end": "2026-12-31", "precision": "year",
              "basis": "documented-point"}, "Noncanonical period bounds"),
            ({"start": "2024-02-01", "end": "2024-02-28", "precision": "month",
              "basis": "documented-point"}, "Noncanonical period bounds"),
            ({"start": "2026-01-01", "end": "2027-12-31", "precision": "year",
              "basis": "documented-point"}, "spans precision buckets"),
            ({"start": "2026-01-01", "end": "2026-12-31", "precision": "year",
              "basis": "source-snapshot"}, "Invalid relationship"),
            ({"start": "2026-12-01", "end": "2026-12-02", "precision": "day",
              "basis": "source-snapshot"}, "Source snapshot requires one exact day"),
        )
        for period, message in invalid_periods:
            with self.subTest(period=period):
                row["period"] = period
                write(self.root, path, row)
                with self.assertRaisesRegex(RelationshipError, message):
                    RelationshipRegistry(self.root)

    def test_implementation_and_ecosystem_cannot_claim_use_domains(self):
        for original, field, term in ((self.rows[0], "application", "data-processing"),
                                      (self.rows[0], "industry", "financial-services"),
                                      (self.rows[3], "application", "data-processing"),
                                      (self.rows[3], "industry", "financial-services")):
            with self.subTest(kind=original["kind"], field=field):
                row = deepcopy(original)
                row[field] = term
                path = f"registry/relationships/{row['id'][:2]}/{row['id']}.json"
                write(self.root, path, row)
                with self.assertRaisesRegex(RelationshipError, "Invalid relationship"):
                    RelationshipRegistry(self.root)
                write(self.root, path, original)

    def test_selected_application_and_industry_definitions_are_frozen(self):
        frozen = self.frozen()
        for plural, term_id in (("applications", "data-processing"),
                                ("industries", "financial-services"),
                                ("applications", "computing")):
            with self.subTest(term=term_id):
                term_path = self.root / "ontology/v1" / plural / f"{term_id}.json"
                original = term_path.read_bytes()
                term = __import__("json").loads(original)
                term["definition"] = "Changed after the source commit."
                term_path.write_bytes(encode(term))
                registry = RelationshipRegistry(self.root)
                with patch("relationships.git_blobs", return_value=frozen):
                    with self.assertRaisesRegex(RelationshipError,
                                                "Selected ontology term differs from frozen source"):
                        registry.selected({"source_commit": REVISION}, self.selected_claims())
                term_path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
