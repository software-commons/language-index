"""The preflight uses the exact pinned SCES schema on synthetic records."""

import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from sces_preflight import POLICY_COMMIT, PreflightError, load_policy, scan


def write(root, relative, value):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n",
                    encoding="utf-8")
    return path


def source(identity="fixture-source"):
    return {
        "kind": "source", "id": identity, "revision": 1,
        "title": "Fixture Manual, Edition 3", "publisher": "Fixture Publisher",
        "release": "fixture-3", "published": "Fixture manual edition 3",
        "locator": "https://example.invalid/manual", "role": "official-documentation",
        "origin": "fixture-publisher", "scope": {"edition": "fixture-manual-3"},
        "access": "public", "reuse": "Fixture only",
        "preservation_limit": "Fixture only", "upstream": [],
        "revalidation": {"due": "2040-01-01T00:00:00Z", "triggers": ["Fixture change"]},
    }


def claim():
    return {
        "kind": "claim", "id": "fixture-identity", "revision": 1,
        "subject": "e-" + "1" * 32, "predicate": "identity-boundary",
        "statement": "Fixture identity assertion.", "value": "fixture-value",
        "category": "documented", "modality": "descriptive",
        "polarity": "affirmative",
        "scope": {"authority": "fixture-publisher", "edition": "fixture-manual-3",
                  "revision": "captured-2026-12-12"},
        "conditions": [], "limitations": [], "risks": [],
        "corroboration_required": False,
        "revalidation": {"due": "2040-01-01T00:00:00Z", "triggers": ["Fixture change"]},
    }


class SCESPreflightTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = Path(os.environ.get("SCES_POLICY_ROOT") or ROOT / "build/policy")
        if not (cls.policy / "evidence/v1/contracts.schema.json").is_file():
            if os.environ.get("GITHUB_ACTIONS") == "true":
                raise AssertionError("CI must supply the pinned SCES policy checkout")
            raise unittest.SkipTest("Set SCES_POLICY_ROOT to the pinned checkout")

    def setUp(self):
        temporary = ROOT / "build/test-temporary"
        temporary.mkdir(parents=True, exist_ok=True)
        self.root = temporary / uuid4().hex
        self.root.mkdir()
        self.addCleanup(lambda: shutil.rmtree(self.root) if
                        self.root.resolve().is_relative_to(temporary.resolve()) else None)
        adoption = self.root / "sces/adoption.json"
        adoption.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "sces/adoption.json", adoption)
        self.source_path = "sces/records/source/fixture-source--1.json"
        self.claim_path = "sces/records/claim/fixture-identity--1.json"
        write(self.root, self.source_path, source())
        write(self.root, self.claim_path, claim())

    def test_pinned_schema_reports_all_scope_fields_and_allows_hyphens(self):
        count, issues = scan(self.root, self.policy)
        self.assertEqual((count, issues), (2, []))
        source_row, claim_row = source(), claim()
        source_row["scope"]["edition"] = "Edition 3 of the fixture manual"
        claim_row["scope"]["edition"] = "Edition 3 of the fixture manual"
        write(self.root, self.source_path, source_row)
        write(self.root, self.claim_path, claim_row)
        count, issues = scan(self.root, self.policy)
        self.assertEqual(count, 2)
        self.assertEqual([(issue.path, issue.field, issue.code) for issue in issues], [
            (self.claim_path, "scope.edition", "schema:pattern"),
            (self.source_path, "scope.edition", "schema:pattern"),
        ])

    def test_changed_mode_includes_staged_and_untracked_without_writing(self):
        changed = claim()
        changed["scope"]["edition"] = "invalid prose edition"
        write(self.root, self.claim_path, changed)
        untracked_path = "sces/records/source/second-source--1.json"
        second = source("second-source")
        second["scope"]["edition"] = "invalid source edition"
        write(self.root, untracked_path, second)
        before_files = {path: (self.root / path).read_bytes()
                        for path in (self.source_path, self.claim_path, untracked_path)}
        commit = b"0" * 40 + b"\n"
        policy_files = (self.policy / "evidence/v1/policy.json",
                        self.policy / "evidence/v1/contracts.schema.json")
        with patch("sces_preflight.git", side_effect=(
                POLICY_COMMIT.encode() + b"\n",
                policy_files[0].read_bytes(), policy_files[1].read_bytes(),
                commit, self.claim_path.encode() + b"\0",
                untracked_path.encode() + b"\0")) as mocked_git:
            count, issues = scan(self.root, self.policy, changed=True)
        self.assertEqual(count, 2)
        self.assertEqual({issue.path for issue in issues}, {self.claim_path, untracked_path})
        self.assertTrue(all(issue.field == "scope.edition" for issue in issues))
        self.assertEqual({path: (self.root / path).read_bytes() for path in before_files},
                         before_files)
        self.assertEqual([call.args[1] for call in mocked_git.call_args_list],
                         ["rev-parse", "show", "show", "rev-parse", "diff", "ls-files"])

    def test_reports_malformed_json_and_record_path(self):
        (self.root / self.claim_path).write_text("{broken", encoding="utf-8")
        misplaced = "sces/records/source/wrong-name.json"
        write(self.root, misplaced, source("other-source"))
        count, issues = scan(self.root, self.policy)
        self.assertEqual(count, 3)
        self.assertIn((self.claim_path, "invalid-json"),
                      {(issue.path, issue.code) for issue in issues})
        self.assertIn((misplaced, "record-path"),
                      {(issue.path, issue.code) for issue in issues})

    def test_rejects_wrong_policy_pin(self):
        with patch("sces_preflight.git", return_value=b"0" * 40):
            with self.assertRaisesRegex(PreflightError, "wrong SCES policy commit"):
                load_policy(self.root, self.policy)

    def test_rejects_dirty_policy_manifest_or_schema(self):
        policy = self.root / "copied-policy"
        for relative in ("evidence/v1/policy.json", "evidence/v1/contracts.schema.json"):
            destination = policy / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.policy / relative, destination)
        committed = {relative: (self.policy / relative).read_bytes()
                     for relative in ("evidence/v1/policy.json",
                                      "evidence/v1/contracts.schema.json")}

        def pinned_git(root, *args):
            if args[0] == "rev-parse":
                return (POLICY_COMMIT + "\n").encode()
            self.assertEqual(args[0], "show")
            return committed[args[1].split(":", 1)[1]]

        with patch("sces_preflight.git", side_effect=pinned_git):
            for relative in committed:
                with self.subTest(path=relative):
                    path = policy / relative
                    original = path.read_bytes()
                    try:
                        path.write_bytes(original + b"\n")
                        with self.assertRaisesRegex(PreflightError,
                                                    "differs from pinned commit"):
                            load_policy(self.root, policy)
                    finally:
                        path.write_bytes(original)

    def test_unreadable_record_directory_fails_closed(self):
        def unreadable(directory, *, followlinks, onerror):
            self.assertFalse(followlinks)
            onerror(PermissionError("fixture directory is unreadable"))

        with patch("sces_preflight.os.walk", side_effect=unreadable):
            with self.assertRaisesRegex(PreflightError, "cannot traverse"):
                scan(self.root, self.policy)


if __name__ == "__main__":
    unittest.main()
