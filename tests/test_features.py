"""Feature projection contract with synthetic evidence only."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from features import (FeatureError, FeatureRegistry, claim_value, continuity_scope,
                      continuity_value, expected_scope)
from index import Index, encode, git_blob_id
from tests.test_ontology import fixture as ontology_fixture, write


SUBJECT = "10000000000000000000000000000000"
FIRST = "20000000000000000000000000000000"
SECOND = "30000000000000000000000000000000"
FINDING = "40000000000000000000000000000000"
CONTINUED = "50000000000000000000000000000000"


class FeatureContract(unittest.TestCase):
    def setUp(self):
        fixture_root = ROOT / "build" / "test-temporary"
        fixture_root.mkdir(parents=True, exist_ok=True)
        self.root = fixture_root / uuid4().hex
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root) if
                        self.root.resolve().is_relative_to(fixture_root.resolve()) else None)
        ontology_fixture(self.root)
        shutil.copyfile(ROOT / "schemas/domain/features-v1.schema.json",
                        self.root / "schemas/domain/features-v1.schema.json")
        write(self.root, f"registry/entities/{SUBJECT[:2]}/{SUBJECT}.json", {
            "id": SUBJECT, "kind": "language", "name": "Synthetic Alpha", "state": "active",
            "aliases": [], "relations": [],
            "identity_claim": {"kind": "claim", "id": "synthetic-identity", "revision": 1}})
        self.source = {"kind": "source", "id": "fixture-source", "revision": 1}
        write(self.root, "sces/records/source/fixture-source--1.json", self.source)
        self.claim = {"kind": "claim", "id": "synthetic-feature", "revision": 1}
        write(self.root, "sces/records/claim/synthetic-feature--1.json", self.claim)
        self.row = {
            "schema": "features-v1", "id": FINDING, "subject": SUBJECT,
            "edition": "unversioned",
            "authority": {"source_ref": self.source, "document_revision": "fixture-manual-r1"},
            "feature": "control.condition", "plane": "executable-expression",
            "support": "native", "conditions": [], "source_refs": [self.source],
            "scope": {}, "claim": self.claim, "limitations": ["Synthetic fixture only"]}
        self.path = self.write_finding(self.row)

    def write_finding(self, row):
        return write(self.root, f"registry/features/{row['id'][:2]}/{row['id']}.json", row)

    def payload(self, row=None, *, polarity="affirmative", dependencies=None):
        row = row or self.row
        if dependencies is None:
            dependencies = [{"basis": source, "relation": "support"}
                            for source in row["source_refs"]]
        return {"claim": {"subject": "e-" + row["subject"],
                          "predicate": "feature-support", "value": claim_value(row),
                          "scope": expected_scope(row), "polarity": polarity},
                "dependencies": dependencies}

    def freeze(self):
        frozen = {}
        for directory in ("registry/features", "ontology/v1/features", "ontology/v1/planes.json",
                          "schemas/domain"):
            target = self.root / directory
            paths = [target] if target.is_file() else list(target.rglob("*.json"))
            frozen[directory] = {path.relative_to(self.root).as_posix(): git_blob_id(path.read_bytes())
                                 for path in paths}
        patcher = patch("features.git_blobs",
                        side_effect=lambda root, commit, directory: frozen[directory])
        patcher.start()
        self.addCleanup(patcher.stop)
        return {"source_commit": "a" * 40, "release": "synthetic-release"}

    def test_empty_registry_is_not_negative_knowledge(self):
        self.path.unlink()
        registry = FeatureRegistry(self.root)
        self.assertEqual(registry.findings, {})
        report = {"source_commit": "a" * 40, "release": "old-qualified-release"}
        with patch("features.git_blobs", return_value={}):
            with self.assertRaisesRegex(FeatureError, "schema differs from frozen source"):
                registry.selected(report, {})
        provisional = registry.project(report, {})
        self.assertEqual(provisional["status"], "provisional-no-selected-feature-claims")
        self.assertNotIn("release", provisional)
        self.assertNotIn("source_commit", provisional)
        report = self.freeze()
        self.assertEqual(registry.selected({"source_commit": "a" * 40}, {}),
                         ([], set(), set()))
        with patch.object(FeatureRegistry, "project", return_value=provisional):
            registry.index = Index(self.root)
            with patch.object(registry.index, "qualified", return_value=(report, {})):
                with self.assertRaisesRegex(FeatureError, "canonical feature build is unavailable"):
                    registry.export("synthetic-policy")

    def test_native_projection_binds_exact_source_scope_and_frozen_terms(self):
        report = self.freeze()
        registry = FeatureRegistry(self.root)
        claims = {(self.claim["id"], 1): self.payload()}
        projected = registry.project(report, claims)
        self.assertEqual(projected["selected_feature_findings"], [self.row])
        self.assertEqual(projected["feature_terms"][0]["id"], "control.condition")
        self.assertEqual(projected["planes"][0]["id"], "executable-expression")
        self.assertEqual(projected["provisional_feature_findings"], 0)
        claims[(self.claim["id"], 1)]["claim"]["scope"]["edition"] = "all-editions"
        with self.assertRaisesRegex(FeatureError, "claim or scope mismatch"):
            registry.selected(report, claims)
        claims[(self.claim["id"], 1)] = self.payload(dependencies=[])
        with self.assertRaisesRegex(FeatureError, "source dependency"):
            registry.selected(report, claims)
        claims[(self.claim["id"], 1)] = self.payload()
        claims[(self.claim["id"], 1)]["claim"]["polarity"] = "documented-absence"
        with self.assertRaisesRegex(FeatureError, "polarity disagrees"):
            registry.selected(report, claims)
        claims[(self.claim["id"], 1)] = self.payload()
        term = self.root / "ontology/v1/features/control.condition.json"
        value = json.loads(term.read_bytes())
        value["definition"] = "Changed after the frozen source commit."
        term.write_bytes(encode(value))
        with self.assertRaisesRegex(FeatureError, "catalog differs from frozen source"):
            FeatureRegistry(self.root).selected(report, claims)

    def test_parent_term_is_frozen_with_selected_child(self):
        child_path = self.root / "ontology/v1/features/control.condition.json"
        child = json.loads(child_path.read_bytes())
        parent = dict(child, id="control.parent", label="Synthetic parent feature",
                      definition="A synthetic grouping term for the test.")
        write(self.root, "ontology/v1/features/control.parent.json", parent)
        child["parent"] = "control.parent"
        child_path.write_bytes(encode(child))
        report = self.freeze()
        registry = FeatureRegistry(self.root)
        claims = {(self.claim["id"], 1): self.payload()}
        self.assertEqual(len(registry.selected(report, claims)[1]), 2)
        parent_path = self.root / "ontology/v1/features/control.parent.json"
        parent["definition"] = "Changed after the source commit."
        parent_path.write_bytes(encode(parent))
        with self.assertRaisesRegex(FeatureError, "catalog differs from frozen source"):
            FeatureRegistry(self.root).selected(report, claims)

    def test_unbounded_negative_conflicts_with_conditional_positive(self):
        positive = deepcopy(self.row)
        positive["support"] = "conditional"
        positive["conditions"] = ["Named option enabled"]
        self.path.write_bytes(encode(positive))
        negative = deepcopy(self.row)
        negative["id"] = CONTINUED
        negative["claim"] = {"kind": "claim", "id": "synthetic-negative", "revision": 1}
        negative["support"] = "unsupported"
        negative["negative_basis"] = "explicit-authority"
        write(self.root, "sces/records/claim/synthetic-negative--1.json", negative["claim"])
        self.write_finding(negative)
        with self.assertRaisesRegex(FeatureError, "Unbounded unsupported"):
            FeatureRegistry(self.root)
        positive["scope"] = {"profile": "option-enabled"}
        negative["scope"] = {"profile": "option-disabled"}
        self.path.write_bytes(encode(positive))
        self.write_finding(negative)
        self.assertEqual(len(FeatureRegistry(self.root).findings), 2)

    def test_unsupported_requires_negative_polarity_and_matching_basis(self):
        row = deepcopy(self.row)
        row["support"] = "unsupported"
        row["negative_basis"] = "explicit-authority"
        self.path.write_bytes(encode(row))
        report = self.freeze()
        registry = FeatureRegistry(self.root)
        claims = {(self.claim["id"], 1): self.payload(row)}
        with self.assertRaisesRegex(FeatureError, "polarity disagrees"):
            registry.selected(report, claims)
        claims[(self.claim["id"], 1)] = self.payload(row, polarity="observed-absence")
        with self.assertRaisesRegex(FeatureError, "Negative basis"):
            registry.selected(report, claims)
        claims[(self.claim["id"], 1)] = self.payload(row, polarity="documented-absence")
        self.assertEqual(registry.selected(report, claims)[0], [row])
        row["support"] = "inapplicable"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(FeatureError, "Invalid feature"):
            FeatureRegistry(self.root)

    def test_conditional_and_edition_boundaries(self):
        row = deepcopy(self.row)
        row["authority"]["document_revision"] = "latest"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(FeatureError, "exact document revision"):
            FeatureRegistry(self.root)
        row["authority"]["document_revision"] = "fixture-manual-r1"
        row["support"] = "conditional"
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(FeatureError, "Invalid feature"):
            FeatureRegistry(self.root)
        row["conditions"] = ["Named profile enabled"]
        self.path.write_bytes(encode(row))
        self.assertIn(FINDING, FeatureRegistry(self.root).findings)
        row["edition"] = FIRST
        self.path.write_bytes(encode(row))
        with self.assertRaisesRegex(FeatureError, "edition does not belong"):
            FeatureRegistry(self.root)

    def test_continuity_requires_selected_prior_basis_and_direct_premises(self):
        for identifier in (FIRST, SECOND):
            write(self.root, f"registry/entities/{identifier[:2]}/{identifier}.json", {
                "id": identifier, "kind": "edition", "name": f"Synthetic edition {identifier[0]}",
                "state": "active", "aliases": [],
                "identity_claim": {"kind": "claim", "id": f"synthetic-edition-{identifier[0]}",
                                   "revision": 1},
                "relations": [{"type": "edition-of", "target": {"id": SUBJECT},
                               "claim": {"kind": "claim", "id": f"synthetic-parent-{identifier[0]}",
                                         "revision": 1}}]})
        prior = deepcopy(self.row)
        prior["edition"] = FIRST
        self.path.write_bytes(encode(prior))
        current = deepcopy(prior)
        current["id"] = CONTINUED
        current["edition"] = SECOND
        current["claim"] = {"kind": "claim", "id": "synthetic-feature-continued", "revision": 1}
        current["continuity"] = {"from": FINDING,
                                 "basis_claim": {"kind": "claim", "id": "synthetic-edition-delta",
                                                 "revision": 1}}
        self.write_finding(current)
        write(self.root, "sces/records/claim/synthetic-feature-continued--1.json", current["claim"])
        write(self.root, "sces/records/claim/synthetic-edition-delta--1.json", {
            **current["continuity"]["basis_claim"], "subject": "e-" + SUBJECT})
        report = self.freeze()
        registry = FeatureRegistry(self.root)
        claims = {(prior["claim"]["id"], 1): self.payload(prior),
                  (current["claim"]["id"], 1): self.payload(current),
                  ("synthetic-edition-delta", 1): {
                      "claim": {"subject": "e-" + SUBJECT, "predicate": "feature-support",
                                "scope": continuity_scope(current, prior),
                                "value": continuity_value(current, prior),
                                "polarity": "affirmative"},
                      "dependencies": []}}
        with self.assertRaisesRegex(FeatureError, "direct SCES premise"):
            registry.selected(report, claims)
        claims[(current["claim"]["id"], 1)]["dependencies"].extend([
            {"basis": prior["claim"], "relation": "premise"},
            {"basis": current["continuity"]["basis_claim"], "relation": "premise"}])
        self.assertEqual(len(registry.selected(report, claims)[0]), 2)
        basis = claims[("synthetic-edition-delta", 1)]["claim"]
        basis["scope"]["from-edition"], basis["scope"]["to-edition"] = (
            basis["scope"]["to-edition"], basis["scope"]["from-edition"])
        with self.assertRaisesRegex(FeatureError, "exact forward edition relationship"):
            registry.selected(report, claims)
        basis["scope"] = continuity_scope(current, prior)
        basis["predicate"] = "language-design"
        with self.assertRaisesRegex(FeatureError, "exact forward edition relationship"):
            registry.selected(report, claims)
        basis["predicate"] = "feature-support"
        basis["value"] = "unrelated selected claim"
        with self.assertRaisesRegex(FeatureError, "exact forward edition relationship"):
            registry.selected(report, claims)

        prior["support"] = current["support"] = "conditional"
        prior["conditions"] = ["Earlier condition"]
        current["conditions"] = ["Changed condition"]
        self.path.write_bytes(encode(prior))
        self.write_finding(current)
        with self.assertRaisesRegex(FeatureError, "same scoped feature"):
            FeatureRegistry(self.root)
        current["conditions"] = prior["conditions"]
        current["scope"] = {"platform": "different"}
        self.write_finding(current)
        with self.assertRaisesRegex(FeatureError, "same scoped feature"):
            FeatureRegistry(self.root)
        prior["support"] = current["support"] = "unsupported"
        prior["conditions"] = current["conditions"] = []
        prior["negative_basis"] = "explicit-authority"
        current["negative_basis"] = "controlled-observation"
        current["scope"] = prior["scope"]
        self.path.write_bytes(encode(prior))
        self.write_finding(current)
        with self.assertRaisesRegex(FeatureError, "same scoped feature"):
            FeatureRegistry(self.root)

    def test_conflicting_language_result_and_separate_implementation_channel(self):
        opposite = deepcopy(self.row)
        opposite["id"] = CONTINUED
        opposite["claim"] = {"kind": "claim", "id": "synthetic-opposite", "revision": 1}
        opposite["support"] = "unsupported"
        opposite["negative_basis"] = "explicit-authority"
        write(self.root, "sces/records/claim/synthetic-opposite--1.json", opposite["claim"])
        self.write_finding(opposite)
        with self.assertRaisesRegex(FeatureError, "Conflicting or duplicate scoped"):
            FeatureRegistry(self.root)
        implementation = "60000000000000000000000000000000"
        write(self.root, f"registry/entities/{implementation[:2]}/{implementation}.json", {
            "id": implementation, "kind": "implementation", "name": "Synthetic implementation",
            "state": "active", "aliases": [], "relations": [],
            "identity_claim": {"kind": "claim", "id": "synthetic-implementation", "revision": 1}})
        subject_path = self.root / f"registry/entities/{SUBJECT[:2]}/{SUBJECT}.json"
        subject = json.loads(subject_path.read_bytes())
        subject["relations"] = [{"type": "implemented-by", "target": {"id": implementation},
                                 "claim": {"kind": "claim", "id": "synthetic-implemented-by",
                                           "revision": 1}}]
        subject_path.write_bytes(encode(subject))
        opposite["support"] = "implementation-extension"
        opposite.pop("negative_basis")
        opposite["provider"] = {"kind": "implementation", "id": implementation,
                                "version": "fixture-v1"}
        self.write_finding(opposite)
        self.assertEqual(len(FeatureRegistry(self.root).findings), 2)


if __name__ == "__main__":
    unittest.main()
