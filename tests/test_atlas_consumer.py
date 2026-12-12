"""Representative offline package and adversarial consumer contract checks."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from atlas_consumer import ConsumerError, Package, encode
from atlas_package import evidence_catalog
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
                     "selected_feature_findings": [{"id": "c" * 32, "subject": SUBJECT,
                                                    "feature": "memory-safety",
                                                    "plane": "runtime-computation",
                                                    "edition": "unversioned",
                                                    "claim": reference("feature")} ]},
        "observations": {"schema": "observations-v1", "release": RELEASE,
                         "source_commit": COMMIT,
                         "selected_observations": [
                             {"id": "d" * 32, "subject": SUBJECT, "metric": "developers",
                              "period": {"precision": "year", "start": "2020-01-01",
                                         "end": "2020-12-31"}, "value": "10",
                              "claim": reference("observation-2020")},
                             {"id": "e" * 32, "subject": SUBJECT, "metric": "developers",
                              "period": {"precision": "year", "start": "2022-01-01",
                                         "end": "2022-12-31"}, "value": "20",
                              "claim": reference("observation-2022")}]},
        "relationships": {"schema": "relationships-v1", "release": RELEASE,
                          "source_commit": COMMIT,
                          "selected_relationships": [
                              {"id": "f" * 32, "subject": SUBJECT,
                               "kind": "commercial-utilization",
                               "claim": reference("relationship")}],
                          "selected_with_provisional_targets": [
                              {"id": "1" * 32, "subject": SUBJECT,
                               "kind": "ecosystem-support",
                               "claim": reference("provisional")} ]},
        "coverage": {"version": "obligation-v1",
                     "scope": "structural research-obligation ledger; selection membership is not SCES validation",
                     "denominators": {"expected_obligations": 3},
                     "statuses": {"established": 1, "unperformed": 2},
                     "explicit_assessments": 1},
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
    def test_evidence_catalog_reproduces_frozen_baseline_metadata(self):
        root = Path(__file__).resolve().parents[1]
        report = read(root / "sces/releases/verified-language-cohort-main-bootstrap-rc1/qualification.json")
        catalog = evidence_catalog(Index(root), report)
        self.assertEqual(catalog["source_commit"], report["source_commit"])
        self.assertIn("ecma262-15-2024", {row["id"] for row in catalog["records"]})

    def test_offline_queries_preserve_gaps_and_provisional_targets(self):
        with TemporaryDirectory() as folder:
            path, digest = write_package(Path(folder))
            package = Package(path, digest)
            self.assertEqual(package.summary()["selected_claims"], 6)
            self.assertEqual(len(package.entity(SUBJECT)["selected_claims"]), 6)
            self.assertEqual(package.lookup("example")[0]["id"], SUBJECT)
            self.assertEqual(package.history(SUBJECT)["historical_claims"], [])
            self.assertEqual(len(package.features(SUBJECT, feature="memory-safety")), 1)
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

    def test_v1_claim_cannot_mask_open_research(self):
        with TemporaryDirectory() as folder:
            assets = fixtures()
            assets["registry"]["release"]["dataset_version"] = "1.0.0"
            path, digest = write_package(Path(folder), assets, dataset_version="1.0.0")
            with self.assertRaisesRegex(ConsumerError, "open research obligations"):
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
