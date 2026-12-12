"""Structural ontology checks use synthetic terms, never production claims."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import unittest
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from ontology import Ontology, OntologyError, encode


def write(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(encode(value))
    return target


def fixture(root):
    prefix = "ontology/v1/"
    schema = json.loads((ROOT / "schemas/domain/ontology-v1.schema.json").read_text(encoding="utf-8"))
    write(root, "schemas/domain/ontology-v1.schema.json", schema)
    write(root, prefix + "planes.json", {"version": "ontology-v1", "planes": [
        {"id": "executable-expression", "label": "Executable expression",
         "definition": "An expression that can be evaluated."}]})
    feature = {"version": "ontology-v1", "kind": "feature", "id": "control.condition",
               "label": "Conditional expression", "definition": "Selects an expression by a condition.",
               "domain": "control", "assessment_question": "Is selection supported?",
               "planes": ["executable-expression"], "scope_requirements": ["edition"],
               "exclusions": []}
    write(root, prefix + "features/control.condition.json", feature)
    write(root, prefix + "applications/computing.json",
          {"version": "ontology-v1", "kind": "application", "id": "computing",
           "label": "Computing", "definition": "General computing application."})
    write(root, prefix + "industries/technology.json",
          {"version": "ontology-v1", "kind": "industry", "id": "technology",
           "label": "Technology", "definition": "Technology industry."})
    write(root, prefix + "metrics/repositories.active.json",
          {"version": "ontology-v1", "kind": "metric", "id": "repositories.active",
           "label": "Active repositories", "definition": "Repositories active in a period.",
           "family": "repositories", "unit": "repositories", "counted_object": "Repository",
           "denominator": "Repositories in the named corpus", "denominator_required": True,
           "required_scope":
           ["period", "corpus", "classifier"], "comparability": "Same corpus and classifier."})
    return feature


class OntologyContract(unittest.TestCase):
    def setUp(self):
        fixture_root = ROOT / "build" / "test-temporary"
        fixture_root.mkdir(parents=True, exist_ok=True)
        self.root = fixture_root / uuid4().hex
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root) if
                        self.root.resolve().is_relative_to(fixture_root.resolve()) else None)

    def test_catalog_is_deterministic_and_read_only(self):
        fixture(self.root)
        before = {path.relative_to(self.root): path.read_bytes()
                  for path in self.root.rglob("*.json")}
        first = encode(Ontology(self.root).export())
        second = encode(Ontology(self.root).export())
        self.assertEqual(first, second)
        self.assertEqual(before, {path.relative_to(self.root): path.read_bytes()
                                  for path in self.root.rglob("*.json")})
        self.assertIn(b'"status":"structural-catalog-only"', first)

    def test_unknown_plane_and_parent_are_rejected(self):
        feature = fixture(self.root)
        changed = deepcopy(feature)
        changed["planes"] = ["unknown-plane"]
        write(self.root, "ontology/v1/features/control.condition.json", changed)
        with self.assertRaisesRegex(OntologyError, "feature contract"):
            Ontology(self.root)
        changed["planes"] = feature["planes"]
        changed["parent"] = "control.missing"
        write(self.root, "ontology/v1/features/control.condition.json", changed)
        with self.assertRaisesRegex(OntologyError, "Unknown features parent"):
            Ontology(self.root)

    def test_parent_cycle_and_misplaced_term_are_rejected(self):
        feature = fixture(self.root)
        child = dict(feature, id="control.other", parent="control.condition")
        write(self.root, "ontology/v1/features/control.other.json", child)
        write(self.root, "ontology/v1/features/control.condition.json",
              dict(feature, parent="control.other"))
        with self.assertRaisesRegex(OntologyError, "Cyclic features parent"):
            Ontology(self.root)
        write(self.root, "ontology/v1/features/control.condition.json", feature)
        misplaced = self.root / "ontology/v1/features/control.other.json"
        misplaced.rename(misplaced.with_name("wrong-name.json"))
        with self.assertRaisesRegex(OntologyError, "Misplaced"):
            Ontology(self.root)

    def test_metric_requires_denominator_and_comparability_boundary(self):
        fixture(self.root)
        metric = self.root / "ontology/v1/metrics/repositories.active.json"
        row = __import__("json").loads(metric.read_text(encoding="utf-8"))
        del row["denominator"]
        write(self.root, "ontology/v1/metrics/repositories.active.json", row)
        with self.assertRaisesRegex(OntologyError, "metric contract"):
            Ontology(self.root)

    def test_machine_schema_rejects_metric_enum_and_invalid_scope_id(self):
        fixture(self.root)
        metric = self.root / "ontology/v1/metrics/repositories.active.json"
        row = json.loads(metric.read_text(encoding="utf-8"))
        row["unit"] = "invented-unit"
        write(self.root, "ontology/v1/metrics/repositories.active.json", row)
        with self.assertRaisesRegex(OntologyError, "Ontology schema rejected"):
            Ontology(self.root)
        row["unit"] = "repositories"
        write(self.root, "ontology/v1/metrics/repositories.active.json", row)
        feature = self.root / "ontology/v1/features/control.condition.json"
        value = json.loads(feature.read_text(encoding="utf-8"))
        value["scope_requirements"] = ["not a scope id"]
        write(self.root, "ontology/v1/features/control.condition.json", value)
        with self.assertRaisesRegex(OntologyError, "Ontology schema rejected"):
            Ontology(self.root)

    def test_production_catalog_has_core_dimensions(self):
        ontology = Ontology(ROOT)
        self.assertTrue({"features", "applications", "industries", "metrics"} <= ontology.terms.keys())
        self.assertTrue({"types", "memory", "concurrency", "query", "hardware"} <=
                        {item["domain"] for item in ontology.terms["features"].values()})
        self.assertTrue({"executable-expression", "structured-data", "hardware-signal"} <=
                        ontology.planes.keys())


if __name__ == "__main__":
    unittest.main()
