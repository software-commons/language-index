"""Research-obligation coverage and terminal evidence requirements."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
import unittest
from uuid import uuid4


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from obligations import Ledger, ObligationError, expected_obligations, obligation_path, scope_token


LANGUAGE_ID = "1" * 32
FAMILY_ID = "2" * 32
IMPLEMENTATION_ID = "3" * 32
CANDIDATE_ID = "4" * 32
CLAIM_REF = {"kind": "claim", "id": "language-identity", "revision": 1}


def fixtures():
    index = SimpleNamespace(
        entities={
            LANGUAGE_ID: {"id": LANGUAGE_ID, "kind": "language", "name": "Example",
                          "identity_claim": CLAIM_REF, "relations": []},
            FAMILY_ID: {"id": FAMILY_ID, "kind": "family", "name": "Example family",
                        "identity_claim": CLAIM_REF, "relations": []},
            IMPLEMENTATION_ID: {"id": IMPLEMENTATION_ID, "kind": "implementation",
                                "name": "Example compiler", "identity_claim": CLAIM_REF,
                                "relations": []},
        },
        candidates={CANDIDATE_ID: {"id": CANDIDATE_ID, "name": "Lead",
                                   "disposition": "unresolved", "reason": "Uninvestigated"}},
        discovery={"cutoff": "2026-12-12"},
    )
    ontology = SimpleNamespace(
        planes={"native": {}, "implementation-extension": {}},
        terms={"features": {"feature.one": {"planes": ["native", "implementation-extension"]}},
               "applications": {"app.one": {}}, "industries": {"industry.one": {}},
               "metrics": {"metric.one": {}}},
    )
    return index, ontology


class ObligationTests(unittest.TestCase):
    def setUp(self):
        sandbox = Path(__file__).resolve().parents[1] / "build"
        sandbox.mkdir(exist_ok=True)
        self.root = sandbox / ("obligation-test-" + uuid4().hex)
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root))
        self.index, self.ontology = fixtures()
        self.key = f"entity:{LANGUAGE_ID}:profile:identity"

    def ledger(self):
        return Ledger(self.root, index=self.index, ontology=self.ontology)

    def claim(self, *, subject=None, predicate="identity-boundary", scope=None):
        folder = self.root / "sces" / "records" / "claim"
        folder.mkdir(parents=True, exist_ok=True)
        row = {"kind": "claim", "id": "language-identity", "revision": 1,
               "subject": subject or "e-" + LANGUAGE_ID,
               "predicate": predicate, "scope": scope or {}}
        (folder / "language-identity--1.json").write_text(json.dumps(row), encoding="utf-8")
        self.disposition()

    def disposition(self, *, revision=1, evidence="supported",
                    verification="independently-reviewed"):
        folder = self.root / "sces" / "records" / "disposition"
        folder.mkdir(parents=True, exist_ok=True)
        row = {"kind": "disposition", "id": "language-identity-assessment",
               "revision": revision, "target": CLAIM_REF,
               "evidence": evidence, "verification": verification}
        if revision > 1:
            row["replaces"] = {"kind": "disposition", "id": row["id"],
                               "revision": revision - 1}
        (folder / f"{row['id']}--{revision}.json").write_text(
            json.dumps(row), encoding="utf-8")

    def evidence(self):
        search_artifact = self.root / "research" / "searches" / "attempt.json"
        search_artifact.parent.mkdir(parents=True, exist_ok=True)
        search_artifact.write_bytes(b"source inspection record\n")
        review_artifact = self.root / "research" / "reviews" / "review.json"
        review_artifact.parent.mkdir(parents=True, exist_ok=True)
        review_artifact.write_bytes(b"independent review record\n")
        return (
            [{"execution": "research-run", "date": "2026-12-10",
              "locator": "publisher archive/catalogue", "outcome": "inspected",
              "note": "Inspected the source relevant to this exact question.",
              "artifact": "research/searches/attempt.json",
              "artifact_sha256": sha256(search_artifact.read_bytes()).hexdigest()}],
            {"execution": "review-run", "date": "2026-12-11",
             "assessment": "Independent review of the exact question.",
             "artifact": "research/reviews/review.json",
             "artifact_sha256": sha256(review_artifact.read_bytes()).hexdigest()},
        )

    def assessment(self, status="established", key=None, *, with_evidence=True):
        search, review = self.evidence() if with_evidence else ([], None)
        return {"version": "obligation-v1", "key": key or self.key, "status": status,
                "summary": "Bounded assessment of the exact question.", "claims": [CLAIM_REF],
                "search": search, "review": review, "reconsider_on": []}

    def save(self, row):
        path = obligation_path(self.root, row["key"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(row), encoding="utf-8")
        return path

    def test_expected_denominator_and_no_category_inference(self):
        keys = dict(expected_obligations(self.index, self.ontology))
        self.assertEqual(len(keys), 48)
        self.assertIn(f"entity:{LANGUAGE_ID}:feature:feature.one:native", keys)
        self.assertIn(f"entity:{LANGUAGE_ID}:metric:metric.one", keys)
        self.assertNotIn(f"entity:{FAMILY_ID}:feature:feature.one:native", keys)
        self.assertIn(f"candidate:{CANDIDATE_ID}:adjudication", keys)
        coverage = self.ledger().coverage()
        self.assertEqual(coverage["denominators"]["expected_obligations"], 48)
        self.assertEqual(coverage["statuses"]["legacy-work"], 3)
        self.assertEqual(coverage["statuses"]["unperformed"], 45)

    def test_established_requires_exact_existing_subject_claim(self):
        self.claim()
        row = self.assessment()
        self.save(row)
        ledger = self.ledger()
        self.assertEqual(ledger.status(self.key), "established")
        self.assertEqual(ledger.coverage()["explicit_assessments_with_all_claims_in_active_selection"], 0)
        row["claims"][0]["revision"] = 2
        with self.assertRaisesRegex(ObligationError, "Missing exact claim"):
            ledger.validate_assessment(row)
        row["claims"][0]["revision"] = 1
        self.claim(subject="e-" + FAMILY_ID)
        with self.assertRaisesRegex(ObligationError, "another entity"):
            ledger.validate_assessment(row)

    def test_terminal_uncertainty_needs_search_and_independent_review(self):
        row = self.assessment("unavailable", key=f"candidate:{CANDIDATE_ID}:adjudication",
                              with_evidence=False)
        row["claims"] = []
        with self.assertRaisesRegex(ObligationError, "needs retained search"):
            self.ledger().validate_assessment(row)
        search_artifact = self.root / "research" / "searches" / "candidate-attempt.json"
        search_artifact.parent.mkdir(parents=True, exist_ok=True)
        search_artifact.write_bytes(b"source inspection attempt\n")
        row["search"] = [{"execution": "research-run", "date": "2026-12-10",
                          "locator": "publisher archive/catalogue", "outcome": "inaccessible",
                          "note": "Original catalogue did not permit inspection.",
                          "artifact": "research/searches/candidate-attempt.json",
                          "artifact_sha256": sha256(search_artifact.read_bytes()).hexdigest()}]
        row["reconsider_on"] = ["Original archive becomes accessible."]
        artifact = self.root / "research" / "reviews" / "candidate-review.json"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"separate review receipt\n")
        row["review"] = {"execution": "research-run", "date": "2026-12-11",
                         "assessment": "Independent assessment of source barrier.",
                         "artifact": "research/reviews/candidate-review.json",
                         "artifact_sha256": sha256(artifact.read_bytes()).hexdigest()}
        with self.assertRaisesRegex(ObligationError, "distinct research execution"):
            self.ledger().validate_assessment(row)
        row["review"]["execution"] = "review-run"
        self.assertTrue(self.ledger().validate_assessment(row))
        row["review"]["artifact_sha256"] = "0" * 64
        with self.assertRaisesRegex(ObligationError, "digest differs"):
            self.ledger().validate_assessment(row)

    def test_all_terminal_states_need_search_and_independent_review(self):
        self.claim()
        for status in ("established", "inapplicable", "disputed", "unavailable"):
            with self.subTest(status=status):
                if status == "inapplicable":
                    self.claim(predicate="investigation-outcome",
                               scope={"dimension": scope_token(self.key)})
                row = self.assessment(status, with_evidence=False)
                if status in {"disputed", "unavailable"}:
                    row["claims"] = []
                    row["reconsider_on"] = ["New controlling source becomes available."]
                with self.assertRaisesRegex(ObligationError, "needs retained search"):
                    self.ledger().validate_assessment(row)
                row["search"], _ = self.evidence()
                with self.assertRaisesRegex(ObligationError, "needs independent review"):
                    self.ledger().validate_assessment(row)

    def test_established_and_inapplicable_need_current_supported_disposition(self):
        self.claim(predicate="investigation-outcome", scope={"dimension": scope_token(self.key)})
        for status in ("established", "inapplicable"):
            row = self.assessment(status)
            if status == "established":
                self.claim()
            else:
                self.claim(predicate="investigation-outcome",
                           scope={"dimension": scope_token(self.key)})
            self.assertTrue(self.ledger().validate_assessment(row))
            self.disposition(revision=2, evidence="insufficient", verification="unverified")
            with self.assertRaisesRegex(ObligationError, "Current SCES disposition"):
                self.ledger().validate_assessment(row)
            self.disposition(revision=2)

    def test_established_feature_requires_matching_term_and_plane(self):
        self.claim(predicate="feature-support", scope={"feature": "feature.one",
                                                        "plane": "native", "support": "native"})
        key = f"entity:{LANGUAGE_ID}:feature:feature.one:native"
        row = self.assessment(key=key)
        self.assertTrue(self.ledger().validate_assessment(row))
        row["key"] = f"entity:{LANGUAGE_ID}:feature:feature.one:implementation-extension"
        with self.assertRaisesRegex(ObligationError, "maps to obligation"):
            self.ledger().validate_assessment(row)

    def test_profile_predicate_must_match_question(self):
        history = f"entity:{LANGUAGE_ID}:profile:history"
        self.claim(predicate="documented-application",
                   scope={"dimension": "history", "application": "finance"})
        with self.assertRaisesRegex(ObligationError, "maps to obligation"):
            self.ledger().validate_assessment(self.assessment(key=history))
        self.claim(predicate="language-history", scope={"dimension": "history"})
        self.assertTrue(self.ledger().validate_assessment(self.assessment(key=history)))

        commercial = f"entity:{LANGUAGE_ID}:profile:commercial-implementation"
        scope = {"dimension": "commercial_implementation"}
        self.claim(predicate="commercial-utilization", scope=scope)
        with self.assertRaisesRegex(ObligationError, "maps to obligation"):
            self.ledger().validate_assessment(self.assessment(key=commercial))
        self.claim(predicate="commercial-implementation", scope=scope)
        self.assertTrue(self.ledger().validate_assessment(self.assessment(key=commercial)))

    def test_profile_rejects_broad_predicates_without_typed_target(self):
        cases = (
            ("implementations", "identity-boundary", "implementation-behavior"),
            ("lineage", "identity-boundary", "language-history"),
            ("licensing", "cross-index-relationship", "language-history"),
            ("governance", "identity-boundary", "language-history"),
            ("adoption", "language-history", "empirical-observation"),
        )
        for dimension, unrelated, relevant in cases:
            with self.subTest(dimension=dimension):
                key = f"entity:{LANGUAGE_ID}:profile:{dimension}"
                scope = {"dimension": scope_token(dimension)}
                self.claim(predicate=unrelated, scope=scope)
                with self.assertRaisesRegex(ObligationError, "maps to obligation"):
                    self.ledger().validate_assessment(self.assessment(key=key))
                self.claim(predicate=relevant, scope=scope)
                self.assertTrue(self.ledger().validate_assessment(self.assessment(key=key)))

    def test_hyphenated_ids_use_reversible_sces_scope_tokens(self):
        self.ontology.terms["features"]["feature-two"] = {
            "planes": ["implementation-extension"]}
        feature_key = f"entity:{LANGUAGE_ID}:feature:feature-two:implementation-extension"
        self.claim(predicate="feature-support",
                   scope={"feature": "feature_two", "plane": "implementation_extension",
                          "support": "implementation_specific"})
        self.assertTrue(self.ledger().validate_assessment(self.assessment(key=feature_key)))
        self.claim(predicate="feature-support",
                   scope={"feature": "feature-two", "plane": "implementation-extension",
                          "support": "implementation_specific"})
        with self.assertRaisesRegex(ObligationError, "maps to obligation"):
            self.ledger().validate_assessment(self.assessment(key=feature_key))

        self.claim(predicate="feature-support",
                   scope={"feature": "feature_two", "plane": "implementation_extension",
                          "support": "inapplicable"})
        with self.assertRaisesRegex(ObligationError, "maps to obligation"):
            self.ledger().validate_assessment(
                self.assessment(status="inapplicable", key=feature_key))
        self.claim(predicate="investigation-outcome",
                   scope={"dimension": scope_token(feature_key)})
        self.assertTrue(self.ledger().validate_assessment(
            self.assessment(status="inapplicable", key=feature_key)))

        profile_key = f"entity:{LANGUAGE_ID}:profile:design-philosophy"
        self.claim(predicate="language-design", scope={"dimension": "design_philosophy"})
        self.assertTrue(self.ledger().validate_assessment(self.assessment(key=profile_key)))
        self.claim(predicate="investigation-outcome",
                   scope={"dimension": scope_token(profile_key)})
        self.assertTrue(self.ledger().validate_assessment(
            self.assessment(status="inapplicable", key=profile_key)))

    def test_misplaced_record_rejected_and_list_bounded(self):
        self.claim()
        row = self.assessment()
        path = self.save(row)
        wrong = path.with_name("0" * 64 + ".json")
        path.rename(wrong)
        with self.assertRaisesRegex(ObligationError, "Misplaced obligation"):
            self.ledger()
        wrong.rename(path)
        page = self.ledger().list_rows(status="unperformed", offset=0, limit=2)
        self.assertEqual(page["total"], 45)
        self.assertEqual(len(page["rows"]), 2)

    def test_candidate_closure_requires_resolved_identity_evidence(self):
        key = f"candidate:{CANDIDATE_ID}:adjudication"
        self.index.candidates[CANDIDATE_ID]["evidence"] = [CLAIM_REF]
        self.claim(subject="c-" + CANDIDATE_ID, predicate="identity-boundary")
        row = self.assessment(key=key)
        with self.assertRaisesRegex(ObligationError, "Unresolved candidate"):
            self.ledger().validate_assessment(row)
        self.index.candidates[CANDIDATE_ID].update(
            disposition="canonical", entity=LANGUAGE_ID)
        self.claim(subject="e-" + LANGUAGE_ID, predicate="language-design")
        with self.assertRaisesRegex(ObligationError, "maps to obligation"):
            self.ledger().validate_assessment(row)
        self.claim(subject="e-" + LANGUAGE_ID, predicate="identity-boundary")
        self.assertTrue(self.ledger().validate_assessment(row))
        row["status"] = "inapplicable"
        with self.assertRaisesRegex(ObligationError, "cannot be inapplicable"):
            self.ledger().validate_assessment(row)


if __name__ == "__main__":
    unittest.main()
