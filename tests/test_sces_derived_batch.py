"""Synthetic derived-premise assembly; no fixture asserts a production fact."""

from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/tools"))
from assemble_sces_batch import ASSESSMENT_CHECKS, assemble, encode, key, make_ref
from export_codex_receipts import ReceiptError


class DerivedPremiseAssembly(unittest.TestCase):
    def setUp(self):
        self.premise_ref = make_ref("claim", "synthetic-premise")
        self.derived_ref = make_ref("claim", "synthetic-derived")
        self.source_ref = make_ref("source", "synthetic-source")
        self.source_edge_ref = make_ref("dependency", "synthetic-source-binding")
        self.premise_edge_ref = make_ref("dependency", "synthetic-premise-binding")
        self.premise = dict(self.premise_ref, category="documented", limitations=["Synthetic only."])
        self.derived = dict(self.derived_ref, category="derived", limitations=["Synthetic only."],
                            method={"path": "sces/artifacts/synthetic-method.txt", "sha256": "b" * 64},
                            derivation="Synthetic named rule over the exact premise revision.")
        self.source = dict(self.source_ref, locator="https://example.invalid/synthetic-source",
                           captured_sha256="a" * 64)
        source_edge = dict(self.source_edge_ref, claim=self.premise_ref,
                           basis=self.source_ref, relation="support")
        premise_edge = dict(self.premise_edge_ref, claim=self.derived_ref,
                            basis=self.premise_ref, relation="premise")
        self.batch = {"claims": [self.premise, self.derived], "sources": [self.source],
                      "dependencies": [source_edge, premise_edge], "research_assessments": []}
        self.review = {"independent_assessments": []}
        checks = dict.fromkeys(ASSESSMENT_CHECKS, "pass")
        self.source_assessment = dict(dependency=self.source_edge_ref, outcome="supports",
                                      checks=checks, reasoning="Synthetic source binding checked.")
        self.premise_assessment = dict(dependency=self.premise_edge_ref, outcome="supports",
                                       checks=checks, reasoning="Synthetic premise and rule checked.")
        for claim, assessment in ((self.premise, self.source_assessment),
                                  (self.derived, self.premise_assessment)):
            row = {"claim": {field: claim[field] for field in ("kind", "id", "revision")},
                   "claim_sha256": sha256(encode(claim)).hexdigest(), "assessment": assessment}
            self.batch["research_assessments"].append(row)
            review = dict(row, assessments=[assessment], conclusion="supported",
                          limitations=["Synthetic only."],
                          challenge={"method": "Synthetic adverse interpretation check",
                                     "results": "No synthetic conflict.", "targeted": True})
            review.pop("assessment")
            self.review["independent_assessments"].append(review)
        self.review["independent_assessments"][1]["reproduction"] = {
            "result": "reproduced", "reason": "Synthetic independent recomputation.",
            "artifact": {"path": "sces/artifacts/synthetic-reproduction.txt", "sha256": "c" * 64},
        }
        receipt = {"source": self.source_ref, "locator": self.source["locator"],
                   "sha256": self.source["captured_sha256"], "capture": "synthetic-capture",
                   "retrieved_at": "2026-01-01T00:01:00Z"}
        primary_trace = b"synthetic-primary-trace\n"
        review_trace = b"synthetic-review-trace\n"
        primary_run = {"execution": "synthetic-primary", "started": "2026-01-01T00:00:00Z",
                       "completed": "2026-01-01T00:01:00Z",
                       "trace": {"path": "sces/artifacts/synthetic-primary.jsonl",
                                 "sha256": sha256(primary_trace).hexdigest()}}
        review_run = {"execution": "synthetic-review", "started": "2026-01-01T00:02:00Z",
                      "completed": "2026-01-01T00:03:00Z",
                      "trace": {"path": "sces/artifacts/synthetic-review.jsonl",
                                "sha256": sha256(review_trace).hexdigest()}}
        self.primary = (primary_run, (primary_run["trace"]["path"], primary_trace),
                        {key(self.source_ref): [receipt]})
        review_receipt = dict(receipt, capture="synthetic-review-capture",
                              retrieved_at="2026-01-01T00:02:30Z")
        self.independent = (review_run, (review_run["trace"]["path"], review_trace),
                            {key(self.source_ref): [review_receipt]})

    def assemble(self):
        return assemble(self.batch, self.review, self.primary, self.independent,
                        "synthetic", set())

    def test_same_batch_premise_keeps_phase_receipts_and_reproduction(self):
        planned = self.assemble()
        verifications = [json.loads(data) for path, data in planned.items()
                         if path.startswith("sces/records/verification/")]
        by_claim_phase = {(row["claim"]["id"], row["phase"]): row for row in verifications}
        for phase in ("research", "independent-review"):
            self.assertEqual(len(by_claim_phase["synthetic-premise", phase]["acquisitions"]), 1)
            self.assertEqual(by_claim_phase["synthetic-derived", phase]["acquisitions"], [])
            self.assertEqual(by_claim_phase["synthetic-derived", phase]["conclusion"], "supported")
        self.assertNotEqual(
            by_claim_phase["synthetic-premise", "research"]["acquisitions"][0]["capture"],
            by_claim_phase["synthetic-premise", "independent-review"]["acquisitions"][0]["capture"])
        self.assertEqual(by_claim_phase["synthetic-derived", "independent-review"]["reproduction"],
                         self.review["independent_assessments"][1]["reproduction"])
        self.assertIn("sces/records/disposition/synthetic-synthetic-derived-r1--1.json", planned)

    def test_unfrozen_or_nonderived_premise_is_rejected(self):
        edge = self.batch["dependencies"][1]
        edge["basis"] = make_ref("claim", "missing-premise")
        with self.assertRaisesRegex(ReceiptError, "same-batch claim"):
            self.assemble()
        edge["basis"] = self.premise_ref
        self.derived["category"] = "documented"
        with self.assertRaisesRegex(ReceiptError, "same-batch claim"):
            self.assemble()

    def test_missing_or_failed_reproduction_cannot_support_derived_claim(self):
        row = self.review["independent_assessments"][1]
        reproduction = row.pop("reproduction")
        with self.assertRaisesRegex(ReceiptError, "Supported derivation requires"):
            self.assemble()
        row["reproduction"] = dict(reproduction, result="failed")
        with self.assertRaisesRegex(ReceiptError, "Supported derivation requires"):
            self.assemble()
        row["conclusion"] = "rejected"
        planned = self.assemble()
        self.assertNotIn("sces/records/disposition/synthetic-synthetic-derived-r1--1.json", planned)
        row.pop("reproduction")
        planned = self.assemble()
        self.assertNotIn("sces/records/disposition/synthetic-synthetic-derived-r1--1.json", planned)

    def test_claim_premise_cycle_is_rejected(self):
        self.premise["category"] = "derived"
        reverse = dict(make_ref("dependency", "reverse-premise"), claim=self.premise_ref,
                       basis=self.derived_ref, relation="premise")
        self.batch["dependencies"].append(reverse)
        with self.assertRaisesRegex(ReceiptError, "Premise dependency cycle"):
            self.assemble()

    def test_premise_citation_or_wrong_relation_is_rejected(self):
        edge = self.batch["dependencies"][1]
        edge["citation"] = {"locator": "fabricated"}
        with self.assertRaisesRegex(ReceiptError, "same-batch claim"):
            self.assemble()
        edge.pop("citation")
        edge["relation"] = "context"
        with self.assertRaisesRegex(ReceiptError, "same-batch claim"):
            self.assemble()
        edge["relation"] = "premise"
        self.batch["dependencies"][0]["relation"] = "premise"
        with self.assertRaisesRegex(ReceiptError, "Source dependency"):
            self.assemble()

    def test_collapsed_research_and_review_execution_is_rejected(self):
        self.independent[0]["execution"] = self.primary[0]["execution"]
        with self.assertRaisesRegex(ReceiptError, "distinct sequential executions"):
            self.assemble()

    def test_mixed_derived_source_still_needs_review_acquisition(self):
        source_ref = make_ref("source", "synthetic-second-source")
        source = dict(source_ref, locator="https://example.invalid/second", captured_sha256="d" * 64)
        edge_ref = make_ref("dependency", "synthetic-second-binding")
        edge = dict(edge_ref, claim=self.derived_ref, basis=source_ref, relation="support")
        assessment = dict(dependency=edge_ref, outcome="supports",
                          checks=dict.fromkeys(ASSESSMENT_CHECKS, "pass"),
                          reasoning="Synthetic second source checked.")
        self.batch["sources"].append(source)
        self.batch["dependencies"].append(edge)
        self.batch["research_assessments"].append({"claim": self.derived_ref,
            "claim_sha256": sha256(encode(self.derived)).hexdigest(), "assessment": assessment})
        self.review["independent_assessments"][1]["assessments"].append(assessment)
        receipt = {"source": source_ref, "locator": source["locator"],
                   "sha256": source["captured_sha256"], "capture": "synthetic-second-primary",
                   "retrieved_at": "2026-01-01T00:01:00Z"}
        self.primary[2][key(source_ref)] = [receipt]
        with self.assertRaisesRegex(ReceiptError, "Missing exact independent-review receipt"):
            self.assemble()


if __name__ == "__main__":
    unittest.main()
