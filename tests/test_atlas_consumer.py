"""Representative offline package and adversarial consumer contract checks."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from atlas_consumer import ConsumerError, Package, encode
from atlas_package import (FROZEN_LEDGER_FILES, FROZEN_LEDGER_SETS,
                           evidence_catalog, freeze_ledger_inputs, selected_definitions)
from index import Index, read


SUBJECT = "a" * 32
COMMIT = "b" * 40
RELEASE = "synthetic-reviewed-cohort"


def reference(identifier):
    return {"kind": "claim", "id": identifier, "revision": 1}


def claim(identifier):
    return {"claim": {"kind": "claim", "id": identifier, "revision": 1,
                      "subject": "e-" + SUBJECT},
            "dependencies": [{"kind": "dependency", "id": "supports-" + identifier,
                              "revision": 1, "claim": reference(identifier),
                              "basis": {"kind": "source", "id": "vendor", "revision": 1}}]}


def fixtures():
    return {
        "registry": {"release": {"release": RELEASE, "dataset_version": "0.2.0",
                                 "source_commit": COMMIT,
                                 "repository": "software-commons/language-index",
                                 "dataset": "language-index", "schema_version": "registry-v1",
                                 "policy": "SCES-1.0", "synthetic": False,
                                 "outcome": "structure-and-recorded-review-qualified",
                                 "claims": [reference(item) for item in
                                            ("identity", "feature", "observation-2020",
                                             "observation-2022", "relationship", "provisional")]},
                     "entities": [{"id": SUBJECT, "name": "Example Language"}],
                     "claims": [claim(item) for item in
                                ("identity", "feature", "observation-2020",
                                 "observation-2022", "relationship", "provisional")]},
        "features": {"schema": "features-v1", "status": "selected-claims-projected",
                     "release": RELEASE, "source_commit": COMMIT,
                     "feature_terms": [{"id": "memory-safety", "definition": "Bounded memory safety"}],
                     "planes": [{"id": "runtime-computation", "definition": "Runtime rules"}],
                     "selected_feature_findings": [{"id": "c" * 32, "subject": SUBJECT,
                                                    "feature": "memory-safety",
                                                    "plane": "runtime-computation",
                                                    "edition": "unversioned",
                                                    "claim": reference("feature")} ]},
        "observations": {"schema": "observations-v1", "release": RELEASE,
                         "source_commit": COMMIT,
                         "selected_observations": [
                             {"id": "d" * 32, "subject": SUBJECT, "metric": "developers",
                              "method": {"id": "survey", "revision": 1},
                              "period": {"precision": "year", "start": "2020-01-01",
                                         "end": "2020-12-31"}, "value": "10",
                              "claim": reference("observation-2020")},
                             {"id": "e" * 32, "subject": SUBJECT, "metric": "developers",
                              "method": {"id": "survey", "revision": 1},
                              "period": {"precision": "year", "start": "2022-01-01",
                                         "end": "2022-12-31"}, "value": "20",
                              "claim": reference("observation-2022")}]},
        "relationships": {"schema": "relationships-v1", "release": RELEASE,
                          "source_commit": COMMIT,
                          "selected_relationships": [
                              {"id": "f" * 32, "subject": SUBJECT,
                               "kind": "commercial-utilization",
                               "application": "web-systems", "industry": "finance",
                               "claim": reference("relationship")}],
                          "selected_with_provisional_targets": [
                              {"id": "1" * 32, "subject": SUBJECT,
                               "kind": "ecosystem-support",
                               "target": {"status": "provisional",
                                          "locator": "https://example.org/tool"},
                               "claim": reference("provisional")} ]},
        "coverage": {"version": "obligation-v1",
                     "scope": "structural research-obligation ledger; selection membership is not SCES validation",
                     "denominators": {"expected_obligations": 3},
                     "statuses": {"established": 1, "unperformed": 2},
                     "by_family": {"candidate": {"established": 1, "unperformed": 2}},
                     "explicit_assessments": 1,
                     "explicit_assessments_with_all_claims_in_active_selection": 1},
        "definitions": {"schema": "atlas-definitions-v1", "release": RELEASE,
                        "source_commit": COMMIT, "ontology_version": "ontology-v1",
                        "metrics": [{"id": "developers", "kind": "metric",
                                     "version": "ontology-v1", "definition": "Survey respondents"}],
                        "applications": [{"id": "web-systems", "kind": "application",
                                          "version": "ontology-v1", "definition": "Web systems"}],
                        "industries": [{"id": "finance", "kind": "industry",
                                        "version": "ontology-v1", "definition": "Financial sector"}],
                        "methods": [{"id": "survey", "revision": 1,
                                     "algorithm": "Count respondents", "population": "Survey frame",
                                     "source_refs": [{"kind": "source", "id": "vendor",
                                                      "revision": 1}]}]},
        "evidence": {"schema": "sces-evidence-catalog-v1", "release": RELEASE,
                    "source_commit": COMMIT,
                    "scope": "archival evidence metadata; inclusion is not selected factual knowledge",
                    "records": [{"kind": "source", "id": "vendor", "revision": 1,
                                 "title": "Vendor manual",
                                 "upstream": [reference("foundational")]},
                                {"kind": "claim", "id": "foundational", "revision": 1,
                                 "subject": "e-" + SUBJECT},
                                {"kind": "dependency", "id": "supports-foundational",
                                 "revision": 1, "claim": reference("foundational"),
                                 "basis": {"kind": "source", "id": "archive", "revision": 1}},
                                {"kind": "source", "id": "archive", "revision": 1,
                                 "title": "Archive capture", "upstream": []}]},
    }


def write_package(directory, assets=None, *, dataset_version="0.2.0"):
    assets = assets or fixtures()
    claims = {row["claim"]["id"]: row["claim"] for row in assets["registry"]["claims"]}
    for name, field in (("features", "selected_feature_findings"),
                        ("observations", "selected_observations"),
                        ("relationships", "selected_relationships"),
                        ("relationships", "selected_with_provisional_targets")):
        for row in assets[name][field]:
            selected = claims.get(row["claim"]["id"])
            if selected is not None:
                selected["predicate"] = ("feature-support" if name == "features" else
                                         "empirical-observation" if name == "observations" else
                                         row["kind"])
                selected["value"] = encode({part: item for part, item in row.items()
                                            if part != "claim"}).decode().removesuffix("\n")
    assets["evidence"]["records"].extend(
        record for bundle in assets["registry"]["claims"]
        for record in ({"kind": "claim", **bundle["claim"]}, *bundle["dependencies"]))
    descriptors = {}
    for name, value in sorted(assets.items()):
        data = encode(value)
        (directory / f"{name}.json").write_bytes(data)
        descriptors[name] = {"path": f"{name}.json", "sha256": sha256(data).hexdigest()}
    manifest = {"schema": "atlas-consumer-v1", "release": RELEASE,
                "dataset_version": dataset_version, "source_commit": COMMIT,
                "artifacts": descriptors}
    data = encode(manifest)
    path = directory / "manifest.json"
    path.write_bytes(data)
    return path, sha256(data).hexdigest()


class AtlasConsumerTests(unittest.TestCase):
    def test_selected_definitions_include_parent_and_frozen_method(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            method = {"id": "survey", "revision": 1, "algorithm": "Count respondents",
                      "population": "Survey frame", "source_refs": []}
            method_path = root / "research/methods/survey--1.json"
            method_path.parent.mkdir(parents=True)
            method_path.write_bytes(encode(method))
            subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.org", "commit", "-qm", "method"],
                           cwd=root, check=True, capture_output=True)
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root).decode().strip()
            ontology = SimpleNamespace(terms={
                "metrics": {"developers": {"id": "developers"}},
                "applications": {"web": {"id": "web"}},
                "industries": {"finance": {"id": "finance"},
                               "banking": {"id": "banking", "parent": "finance"}},
            })
            observations = [{"metric": "developers", "industry": "banking",
                             "method": {"id": "survey", "revision": 1}}]
            relationships = [{"application": "web", "industry": "banking"}]
            args = (SimpleNamespace(root=root), {"source_commit": commit, "release": RELEASE},
                    ontology, SimpleNamespace(methods={("survey", 1): method}),
                    observations, relationships)
            result = selected_definitions(*args)
            self.assertEqual([row["id"] for row in result["industries"]],
                             ["banking", "finance"])
            self.assertEqual(result["methods"][0]["algorithm"], "Count respondents")
            method_path.write_bytes(b'{}\n')
            with self.assertRaisesRegex(ConsumerError, "differs from frozen"):
                selected_definitions(*args)

    def test_coverage_rejects_changed_candidate_assessment_and_receipt(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in FROZEN_LEDGER_SETS:
                (root / name).mkdir(parents=True)
            for name in FROZEN_LEDGER_FILES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"{}\n")
            candidate = root / "registry/candidates/ab/ab.json"
            candidate.parent.mkdir(parents=True)
            candidate.write_bytes(b'{"status":"unresolved"}\n')
            assessment = root / "research/obligations/v1/ab/ab.json"
            assessment.parent.mkdir(parents=True)
            assessment.write_bytes(b'{"status":"investigating"}\n')
            receipt = root / "research/receipts/search.jsonl"
            receipt.parent.mkdir(parents=True)
            receipt.write_bytes(b'{"checked":true}\n')
            subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.org", "commit", "-qm", "frozen"],
                           cwd=root, check=True, capture_output=True)
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root).decode().strip()
            report = {"source_commit": commit, "claims": []}
            ledger = SimpleNamespace(assessments={"example": {
                "search": [{"artifact": "research/receipts/search.jsonl"}], "review": None}},
                                     selection=set())
            (root / "sces/publication.json").write_bytes(b'{}\n')
            freeze_ledger_inputs(SimpleNamespace(root=root), report, ledger)
            candidate.write_bytes(b'{"status":"canonical"}\n')
            with self.assertRaisesRegex(ConsumerError, "registry/candidates"):
                freeze_ledger_inputs(SimpleNamespace(root=root), report, ledger)
            candidate.write_bytes(b'{"status":"unresolved"}\n')
            assessment.write_bytes(b'{"status":"unavailable"}\n')
            with self.assertRaisesRegex(ConsumerError, "research/obligations/v1"):
                freeze_ledger_inputs(SimpleNamespace(root=root), report, ledger)
            assessment.write_bytes(b'{"status":"investigating"}\n')
            receipt.write_bytes(b'{"checked":false}\n')
            with self.assertRaisesRegex(ConsumerError, "Research receipt differs"):
                freeze_ledger_inputs(SimpleNamespace(root=root), report, ledger)

    def test_evidence_catalog_reproduces_frozen_baseline_metadata(self):
        root = Path(__file__).resolve().parents[1]
        report = read(root / "sces/releases/verified-language-cohort-main-bootstrap-rc1/qualification.json")
        catalog = evidence_catalog(Index(root), report)
        self.assertEqual(catalog["source_commit"], report["source_commit"])
        self.assertIn("ecma262-15-2024", {row["id"] for row in catalog["records"]})
        payload = read(root / "sces/releases/verified-language-cohort-main-bootstrap-rc1/claims.json")
        dependencies = {}
        for row in catalog["records"]:
            if row["kind"] == "dependency":
                target = row["claim"]
                dependencies.setdefault((target["id"], target["revision"]), []).append(row)
        self.assertEqual(len(payload), 264)
        for bundle in payload:
            claim = bundle["claim"]
            key = claim["id"], claim["revision"]
            self.assertEqual(sorted(encode(row) for row in bundle["dependencies"]),
                             sorted(encode(row) for row in dependencies.get(key, [])))

    def test_offline_queries_preserve_gaps_and_provisional_targets(self):
        with TemporaryDirectory() as folder:
            path, digest = write_package(Path(folder))
            package = Package(path, digest)
            self.assertEqual(package.summary()["selected_claims"], 6)
            self.assertEqual(len(package.entity(SUBJECT)["selected_claims"]), 6)
            self.assertEqual(package.lookup("example")[0]["id"], SUBJECT)
            self.assertEqual(package.history(SUBJECT)["historical_claims"], [])
            self.assertEqual(len(package.features(SUBJECT, feature="memory-safety")), 1)
            self.assertEqual(package.definition("metric", "developers")["definition"],
                             "Survey respondents")
            self.assertEqual(package.definition("method", "survey", 1)["algorithm"],
                             "Count respondents")
            self.assertEqual(package.observations(SUBJECT, start="2021-01-01",
                                                  end="2021-12-31"), [])
            self.assertEqual([row["value"] for row in package.observations(
                SUBJECT, start="2022-01-01")], ["20"])
            self.assertEqual(len(package.relationships(SUBJECT)["selected_relationships"]), 1)
            self.assertEqual(len(package.relationships(SUBJECT)["selected_with_provisional_targets"]), 1)
            evidence = package.provenance("feature", 1)
            self.assertEqual({row["title"] for row in evidence["sources"]},
                             {"Vendor manual", "Archive capture"})
            self.assertEqual(evidence["archival_premises_are_not_selected"],
                             [("foundational", 1)])

    def test_manifest_digest_and_asset_bytes_must_match(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path, digest = write_package(root)
            with self.assertRaisesRegex(ConsumerError, "Manifest SHA-256 mismatch"):
                Package(path, "0" * 64)
            (root / "features.json").write_bytes(b"{}\n")
            with self.assertRaisesRegex(ConsumerError, "features asset SHA-256 mismatch"):
                Package(path, digest)

    def test_cross_asset_release_and_selection_are_bound(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["features"]["release"] = "different-release"
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "features does not bind"):
                Package(path, digest)
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["features"]["selected_feature_findings"][0]["claim"] = reference("unselected")
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "not selected"):
                Package(path, digest)

    def test_provisional_target_cannot_enter_canonical_relationships(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            row = assets["relationships"]["selected_with_provisional_targets"].pop()
            assets["relationships"]["selected_relationships"].append(row)
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "wrong partition"):
                Package(path, digest)

    def test_derived_input_needs_selected_direct_premise(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            derived = assets["observations"]["selected_observations"][1]
            derived["observation_class"] = "derived-estimate"
            derived["input_observations"] = ["d" * 32]
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "direct premise"):
                Package(path, digest)

    def test_provenance_cannot_gain_unbundled_dependency(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["evidence"]["records"].append(
                {"kind": "dependency", "id": "extra-feature-source", "revision": 1,
                 "claim": reference("feature"),
                 "basis": {"kind": "source", "id": "archive", "revision": 1}})
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "bundle omits"):
                Package(path, digest)

    def test_v1_claim_cannot_mask_open_research(self):
        for version in ("1.0.0", "1.0.1"):
            with self.subTest(version=version), TemporaryDirectory() as folder:
                assets = fixtures()
                assets["registry"]["release"]["dataset_version"] = version
                path, digest = write_package(Path(folder), assets, dataset_version=version)
                with self.assertRaisesRegex(ConsumerError, "open research obligations"):
                    Package(path, digest)

    def test_final_v1_requires_selected_claims_for_established_assessments(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["registry"]["release"]["dataset_version"] = "1.0.1"
            assets["coverage"]["statuses"] = {"established": 3}
            assets["coverage"]["by_family"] = {"candidate": {"established": 3}}
            assets["coverage"]["explicit_assessments"] = 3
            assets["coverage"]["explicit_assessments_with_all_claims_in_active_selection"] = 2
            path, digest = write_package(Path(folder), assets, dataset_version="1.0.1")
            with self.assertRaisesRegex(ConsumerError, "open research obligations"):
                Package(path, digest)

    def test_final_v1_stays_closed_without_temporal_research_contract(self):
        for version in ("1.0.0", "1.0.1"):
            for spoofed in (False, True):
                with self.subTest(version=version, spoofed=spoofed), TemporaryDirectory() as folder:
                    assets = fixtures()
                    assets["registry"]["release"]["dataset_version"] = version
                    assets["coverage"]["statuses"] = {"established": 3}
                    assets["coverage"]["by_family"] = {"candidate": {"established": 3}}
                    assets["coverage"]["explicit_assessments"] = 3
                    assets["coverage"]["explicit_assessments_with_all_claims_in_active_selection"] = 3
                    if spoofed:
                        assets["coverage"]["temporal_research_window"] = {
                            "status": "independently-reviewed"}
                    path, digest = write_package(Path(folder), assets, dataset_version=version)
                    with self.assertRaisesRegex(ConsumerError, "temporal research-window"):
                        Package(path, digest)

    def test_noncanonical_dataset_versions_cannot_bypass_final_guard(self):
        for version in ("01.0.0", "1.00.0", "1.0.00", "1.0.0-01"):
            with self.subTest(version=version), TemporaryDirectory() as folder:
                assets = fixtures()
                assets["registry"]["release"]["dataset_version"] = version
                assets["coverage"]["statuses"] = {"established": 3}
                assets["coverage"]["by_family"] = {"candidate": {"established": 3}}
                assets["coverage"]["explicit_assessments"] = 3
                assets["coverage"]["explicit_assessments_with_all_claims_in_active_selection"] = 3
                path, digest = write_package(Path(folder), assets, dataset_version=version)
                with self.assertRaisesRegex(ConsumerError,
                                            "Invalid manifest|Invalid canonical dataset version"):
                    Package(path, digest)

    def test_negative_coverage_count_is_invalid(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["coverage"]["statuses"] = {"established": -1, "disputed": 4}
            assets["coverage"]["by_family"] = {"candidate": {"established": -1,
                                                                  "disputed": 4}}
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "coverage totals"):
                Package(path, digest)

    def test_selected_observation_and_relationship_need_definitions(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["definitions"]["methods"] = []
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "offline method"):
                Package(path, digest)
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["definitions"]["industries"] = []
            path, digest = write_package(Path(folder), assets)
            with self.assertRaisesRegex(ConsumerError, "offline application or industry"):
                Package(path, digest)

    def test_manifest_cannot_escape_package_directory(self):
        with TemporaryDirectory() as folder:
            path, _ = write_package(Path(folder))
            manifest = json.loads(path.read_text())
            manifest["artifacts"]["registry"]["path"] = "dir/../../outside.json"
            data = encode(manifest)
            path.write_bytes(data)
            with self.assertRaisesRegex(ConsumerError, "Unsafe registry path"):
                Package(path, sha256(data).hexdigest())


if __name__ == "__main__":
    unittest.main()
