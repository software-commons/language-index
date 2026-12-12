"""Reproduce the selected-evidence chain for explicit identity obligations.

This is read-only and checks frozen records, receipt traces, mapping reviews,
and active selection membership. It does not reacquire publisher source bodies
or replace the pinned SCES/domain validators.
"""

import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RELEASE = "verified-language-cohort-main-bootstrap-rc1"
RELEASE_REPORT_SHA256 = "0396e0b66ed1b3182e3fd70eef13fdef3dda2e4e93f4306156157a9ded6ead06"
RELEASE_CLAIMS_SHA256 = "eaa0cea005a07afd071c29bc1ef7c82c61ed55f89048251bf8a36172c8bc067e"
PUBLICATION_SHA256 = "afd3972d353739c1372e71528f611d05afc4e395cda6d64671f2b361f3d3d4cf"
WOLFRAM_KEY = "entity:2fc7c71b65225a768105274ff37d5933:profile:identity"
# Frozen at the qualification's source commit, 7b067f2c5b20c9e2c9a7b9bda686b3e1de6656e3.
# Each manifest hashes sorted [relative path, full-file SHA-256] pairs.
SOURCE_RECORDS_SHA256 = "30179a5d4c028fb4361a98d3a7810aa7929249be7b0d34f41ec0e3f2d9ad418d"
ENTITY_RECORDS_SHA256 = "5157f5630a0ac94d43826e9df389f20ccb34b6ad3f036e66ffd7864fdd793e05"
CHECKS = {"applicability", "authenticity", "contradiction", "integrity", "interpretation", "relevance"}
APPROVED_REVIEWS = {
    "research/reviews/python-identity-obligation-mapping-2026-12-12.md": ("7c19c493bd2c64f4f7f857f43d583fe7d830d75d118d38aad7a9df667d820f6a", "codex-collaboration-task:/root/gawk_identity_remedy"),
    "research/reviews/priority-a-identity-obligation-batch-review-2026-12-12.md": ("a4f34e37b30a55dbbfd608e801e383b34a43ae1d192e4a052d45fec3af9f3f0a", "codex-collaboration-task:/root/gawk_identity_remedy"),
    "research/reviews/identity-obligation-continuation-review-2026-12-12.md": ("95a2a3ea57117c0e88ad15052108c350791d7f97756818ca08f80af96d4bd7b6", "codex-collaboration-task:/root/scope_roster_design"),
    "research/reviews/identity-obligation-vb-sql-review-2026-12-12.md": ("692cafe08b38a6c12d088d07dc655b8046c233d6a4973183a93c74b822f8938a", "codex-collaboration-task:/root/scope_roster_design"),
    "research/reviews/identity-obligation-breadth-review-2026-12-12.md": ("682a931317079fddaca2e7cbf98ce19473e9a5f5c8aece4da86ebfa2f34f8bd5", "codex-collaboration-task:/root/industrial_census_review"),
    "research/reviews/identity-obligation-batch2-review-2026-12-12.md": ("ad840f019e32dcf049dc4e7936a0e408ec8b00f433b5da1522d54382165fb3f9", "codex-collaboration-task:/root/industrial_census_review"),
    "research/reviews/identity-obligation-batch3-review-2026-12-12.md": ("bcdb559602bd701629751cf272317ebbf3c9722b4fd763ceddbb3d6bb29d0c41", "codex-collaboration-task:/root/industrial_census_review"),
    "research/reviews/identity-obligation-remainder-review-2026-12-12.md": ("4d8a262af8647bb7c01182cc03d9e3fcefb53c40314b92ae3e30f072bb855a3e", "codex-collaboration-task:/root/industrial_census_review"),
    "research/reviews/wolfram-v143-reacquisition-review-2026-12-12.md": ("d4094392a1496bab1b0e8829102a1b018d1c2613f837c1287d0784ae58cb6b68", "codex-collaboration-task:/root/industrial_census_review"),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_sha256(digests: dict[str, str]) -> str:
    pairs = sorted(digests.items())
    return sha(json.dumps(pairs, ensure_ascii=True, separators=(",", ":")).encode("utf-8"))


def read(path: str) -> dict:
    return json.loads((ROOT / path).read_bytes())


def record(kind: str, ref: dict) -> tuple[dict, str]:
    path = f"sces/records/{kind}/{ref['id']}--{ref['revision']}.json"
    return read(path), path


def when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


report_path = f"sces/releases/{RELEASE}/qualification.json"
claims_path = f"sces/releases/{RELEASE}/claims.json"
report_bytes = (ROOT / report_path).read_bytes()
claims_bytes = (ROOT / claims_path).read_bytes()
publication_bytes = (ROOT / "sces/publication.json").read_bytes()
require(sha(report_bytes) == RELEASE_REPORT_SHA256, report_path)
require(sha(claims_bytes) == RELEASE_CLAIMS_SHA256, claims_path)
require(sha(publication_bytes) == PUBLICATION_SHA256, "sces/publication.json")
report = json.loads(report_bytes)
selection = json.loads(claims_bytes)
publication = json.loads(publication_bytes)
require(report["release"] == publication["release"] == RELEASE, "active release")
require(report["claims"] == publication["claims"] and report["selection_sha256"] == PUBLICATION_SHA256, "release selection")
require(report["source_commit"] == publication["source_commit"], "source commit")
require(report["artifacts"] == [{"path": claims_path, "sha256": RELEASE_CLAIMS_SHA256}], "release claims artifact")
selected_keys = [(row["claim"]["id"], row["claim"]["revision"]) for row in selection]
active_keys = [(row["id"], row["revision"]) for row in publication["claims"]]
require(len(selected_keys) == len(set(selected_keys)) == len(active_keys) == len(set(active_keys)), "duplicate selected claim")
selected = dict(zip(selected_keys, selection))
active_refs = set(active_keys)
require(set(selected) == active_refs, "selection payload membership")
qualified_verifications = {(row["record"]["id"], row["record"]["revision"]): row for row in report["verifications"]}
require(len(qualified_verifications) == len(report["verifications"]), "duplicate qualified verification")
all_dispositions = [json.loads(path.read_bytes()) for path in (ROOT / "sces/records/disposition").glob("*.json")]
trace_cache: dict[str, tuple[bytes, list[dict]]] = {}
source_records: dict[str, str] = {}


def trace(path: str) -> tuple[bytes, list[dict]]:
    if path not in trace_cache:
        raw = (ROOT / path).read_bytes()
        trace_cache[path] = raw, [json.loads(line) for line in raw.splitlines()]
    return trace_cache[path]


def phase(ref: dict, expected_phase: str, claim_ref: dict, claim_hash: str, deps: list[dict]) -> dict:
    item, path = record("verification", ref)
    require(item["phase"] == expected_phase and item["conclusion"] == "supported", path)
    require(item["claim"] == claim_ref and item["claim_sha256"] == claim_hash, path)
    run = item["run"]
    qualified = qualified_verifications.get((ref["id"], ref["revision"]))
    require(qualified is not None and qualified["record"] == ref, path)
    require(qualified["record_sha256"] == sha((ROOT / path).read_bytes()), path)
    require(qualified["execution"] == run["execution"] and qualified["phase"] == expected_phase and
            qualified["result"] == "supported", path)
    raw_trace, events = trace(run["trace"]["path"])
    require(sha(raw_trace) == run["trace"]["sha256"], run["trace"]["path"])
    require(when(run["started"]) <= when(run["completed"]), path)
    dep_refs = {(dep["id"], dep["revision"]) for dep in deps}
    dep_basis = {(dep["id"], dep["revision"]): dep["basis"] for dep in deps}
    require(len(dep_refs) == len(deps) == len(dep_basis), path)
    assessments = item["assessments"]
    require(len(assessments) == len(deps) and
            {(a["dependency"]["id"], a["dependency"]["revision"]) for a in assessments} == dep_refs, path)
    for assessment in assessments:
        require(assessment["outcome"] == "supports", path)
        require(set(assessment["checks"]) == CHECKS and set(assessment["checks"].values()) == {"pass"}, path)
    source_deps = set()
    require(len(item["acquisitions"]) == len(deps), path)
    for acq in item["acquisitions"]:
        dep_ref = acq["dependency"]
        source_ref = acq["source"]
        dep_key = (dep_ref["id"], dep_ref["revision"])
        require(dep_key in dep_basis and source_ref == dep_basis[dep_key], path)
        source, source_path = record("source", source_ref)
        source_hash = sha((ROOT / source_path).read_bytes())
        require(source_records.get(source_path, source_hash) == source_hash, source_path)
        source_records[source_path] = source_hash
        require(source["captured_sha256"] == acq["sha256"] and source["locator"] == acq["locator"], source_path)
        matches = [event for event in events if event.get("capture") == acq["capture"]]
        require(len(matches) == 1, path)
        event = matches[0]
        for key, value in {
            "event": "direct-inspection",
            "execution": run["execution"],
            "source": source_ref,
            "locator": acq["locator"],
            "sha256": acq["sha256"],
            "retrieved_at": acq["retrieved_at"],
        }.items():
            require(event.get(key) == value, path)
        require(when(run["started"]) <= when(acq["retrieved_at"]) <= when(run["completed"]), path)
        source_deps.add(dep_key)
    require(source_deps == dep_refs, path)
    return item


checked = []
for path in sorted((ROOT / "research/obligations/v1").glob("*/*.json")):
    item = json.loads(path.read_bytes())
    key = item["key"]
    if not key.endswith(":profile:identity"):
        continue
    require(item["version"] == "obligation-v1" and item["status"] == "established", str(path))
    key_hash = sha(key.encode("utf-8"))
    require(path.relative_to(ROOT).as_posix() == f"research/obligations/v1/{key_hash[:2]}/{key_hash}.json", key)
    entity_id = key.split(":", 2)[1]
    entity = read(f"registry/entities/{entity_id[:2]}/{entity_id}.json")
    require(len(item["claims"]) == 1 and entity["identity_claim"] == item["claims"][0], key)
    ref = item["claims"][0]
    claim, claim_path = record("claim", ref)
    claim_hash = sha((ROOT / claim_path).read_bytes())
    require(claim["predicate"] == "identity-boundary" and claim["subject"] == f"e-{entity_id}", key)
    identity = (ref["id"], ref["revision"])
    require(identity in active_refs and identity in selected, key)
    selected_row = selected[identity]
    require(selected_row["claim"] == claim, key)
    deps = selected_row["dependencies"]
    require(bool(deps), key)
    for dep in deps:
        frozen, _ = record("dependency", dep)
        require(frozen == dep and frozen["claim"] == ref and frozen["relation"] == "support", key)
    states = [d for d in all_dispositions if d["target"] == ref]
    require(bool(states), key)
    state = sorted(states, key=lambda d: (d["recorded"], d["revision"]))[-1]
    require(state["evidence"] == "supported" and state["verification"] == "independently-reviewed", key)
    research = phase(state["research"], "research", ref, claim_hash, deps)
    review = phase(state["review"], "independent-review", ref, claim_hash, deps)
    require(research["run"]["execution"] != review["run"]["execution"], key)
    require(when(research["run"]["completed"]) <= when(review["run"]["started"]), key)
    require(when(review["run"]["completed"]) <= when(state["recorded"]), key)
    require(Counter(search["locator"] for search in item["search"]) ==
            Counter(acq["locator"] for acq in research["acquisitions"]), key)
    for search in item["search"]:
        require(search["artifact"] == research["run"]["trace"]["path"] and
                search["artifact_sha256"] == research["run"]["trace"]["sha256"], key)
        require(search["execution"] == research["run"]["execution"] and search["outcome"] == "inspected", key)
        require(search["locator"] in {acq["locator"] for acq in research["acquisitions"]}, key)
    mapping_review = item["review"]
    approved = APPROVED_REVIEWS.get(mapping_review["artifact"])
    require(approved is not None and
            (mapping_review["artifact_sha256"], mapping_review["execution"]) == approved and
            mapping_review["date"] == "2026-12-12", key)
    review_bytes = (ROOT / mapping_review["artifact"]).read_bytes()
    require(sha(review_bytes) == approved[0], key)
    review_text = review_bytes.decode("utf-8")
    require(entity_id in review_text and ref["id"] in review_text and
            "profile:identity" in review_text and "2026-12-12" in review_text, key)
    if key == WOLFRAM_KEY:
        require(mapping_review["artifact"] ==
                "research/reviews/wolfram-v143-reacquisition-review-2026-12-12.md" and
                "Verdict: CLEAR the narrow" in review_text, key)
    checked.append(key)

expected = {}
entity_records: dict[str, str] = {}
for path in sorted((ROOT / "registry/entities").glob("*/*.json")):
    raw = path.read_bytes()
    entity = json.loads(raw)
    entity_records[path.relative_to(ROOT).as_posix()] = sha(raw)
    identifier = entity["id"]
    key = f"entity:{identifier}:profile:identity"
    expected[key] = entity["identity_claim"]
    require((entity["identity_claim"]["id"], entity["identity_claim"]["revision"]) in active_refs, key)
identity_refs = [(ref["id"], ref["revision"]) for ref in expected.values()]
require(len(expected) == 53 and len(identity_refs) == len(set(identity_refs)), "identity population")
open_keys = set(expected) - set(checked)
require(not open_keys and set(checked) == set(expected),
        "frozen identity cohort membership")
require(len(entity_records) == 53 and manifest_sha256(entity_records) == ENTITY_RECORDS_SHA256,
        "entity records differ from frozen source commit")
require(len(source_records) == 51 and manifest_sha256(source_records) == SOURCE_RECORDS_SHA256,
        "selected source records differ from frozen source commit")
print(json.dumps({"validated_identity_obligations": len(checked),
                  "open_identity_keys": sorted(open_keys),
                  "release_report_sha256": RELEASE_REPORT_SHA256,
                  "phase_chain": "qualified-records-and-receipts-match",
                  "mapping_reviews": "pinned-report-references"}, sort_keys=True))
