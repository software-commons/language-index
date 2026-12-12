"""Read-only independent audit of the Python identity obligation pilot."""

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
KEY = "entity:fa7ef34c99ea49b697b43076d17ca783:profile:identity"
ASSESSMENT = ROOT / "research/obligations/v1" / sha256(KEY.encode()).hexdigest()[:2] / (
    sha256(KEY.encode()).hexdigest() + ".json"
)


def read(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def git_oid(commit, relative):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", f"{commit}:{relative}"], text=True
    ).strip()


assessment = json.loads(ASSESSMENT.read_text(encoding="utf-8"))
assert assessment["key"] == KEY and assessment["status"] == "established"
assert len(assessment["claims"]) == 1
ref = assessment["claims"][0]
assert ref == {"kind": "claim", "id": "python-313-language-identity", "revision": 2}

entity_path = "registry/entities/fa/fa7ef34c99ea49b697b43076d17ca783.json"
claim_path = "sces/records/claim/python-313-language-identity--2.json"
entity = read(entity_path)
claim_bytes = (ROOT / claim_path).read_bytes()
claim = json.loads(claim_bytes)
assert entity["identity_claim"] == ref
assert claim["subject"] == "e-" + entity["id"]
assert claim["predicate"] == "identity-boundary"
assert claim["value"] == '{"kind":"language","name":"Python","state":"active"}'
assert entity["kind"] == "language" and entity["name"] == "Python" and entity["state"] == "active"

selection = read("sces/publication.json")
assert ref in selection["claims"]
release = selection["release"]
report = read(f"sces/releases/{release}/qualification.json")
payload = read(f"sces/releases/{release}/claims.json")
matched = [item for item in payload if item["claim"]["id"] == ref["id"]]
assert len(matched) == 1 and matched[0]["claim"] == claim
assert git_oid(report["source_commit"], claim_path) == git_oid("HEAD", claim_path)
assert git_oid(report["source_commit"], entity_path) == git_oid("HEAD", entity_path)

source = read("sces/records/source/python-313-introduction--1.json")
dependency = read("sces/records/dependency/supports-python-313-language-identity-r2--1.json")
assert dependency["claim"] == ref
assert dependency["basis"] == {"kind": "source", "id": source["id"], "revision": 1}
claim_sha = sha256(claim_bytes).hexdigest()

phase_records = {}
for phase in ("research", "review"):
    verification = read(
        f"sces/records/verification/python-pilot-{phase}-python-313-language-identity-r2--1.json"
    )
    assert verification["claim"] == ref and verification["claim_sha256"] == claim_sha
    assert verification["conclusion"] == "supported"
    acquisition = [
        a for a in verification["acquisitions"]
        if a["dependency"] == {"kind": "dependency", "id": dependency["id"], "revision": 1}
    ]
    assert len(acquisition) == 1
    assert acquisition[0]["source"] == {"kind": "source", "id": source["id"], "revision": 1}
    assert acquisition[0]["locator"] == source["locator"]
    assert acquisition[0]["sha256"] == source["captured_sha256"]
    artifact_path = verification["run"]["trace"]["path"]
    artifact_bytes = (ROOT / artifact_path).read_bytes()
    artifact_sha = sha256(artifact_bytes).hexdigest()
    assert artifact_sha == verification["run"]["trace"]["sha256"]
    if phase == "research":
        assert artifact_path == assessment["search"][0]["artifact"]
        assert artifact_sha == assessment["search"][0]["artifact_sha256"]
        assert verification["run"]["execution"] == assessment["search"][0]["execution"]
    else:
        assert artifact_path == "sces/artifacts/python-corrected-review.jsonl"
        assert artifact_sha == "44cdb4e694058752f58358e4c95c0db277b096a524cd843795ebfefbaa13a2c3"
    receipts = [json.loads(line) for line in artifact_bytes.decode("utf-8").splitlines()]
    assert any(
        event.get("capture") == acquisition[0]["capture"]
        and event.get("execution") == verification["run"]["execution"]
        and event.get("event") == "direct-inspection"
        for event in receipts
    )
    phase_records[phase] = verification

research = phase_records["research"]["run"]
review = phase_records["review"]["run"]
assert research["execution"] != review["execution"]
assert datetime.fromisoformat(research["completed"].replace("Z", "+00:00")) < datetime.fromisoformat(
    review["started"].replace("Z", "+00:00")
)

disposition = read("sces/records/disposition/python-pilot-python-313-language-identity-r2--1.json")
assert disposition["target"] == ref
assert disposition["evidence"] == "supported"
assert disposition["verification"] == "independently-reviewed"
assert disposition["research"] == {"kind": "verification", "id": phase_records["research"]["id"], "revision": 1}
assert disposition["review"] == {"kind": "verification", "id": phase_records["review"]["id"], "revision": 1}

mapping_review = assessment["review"]
assert mapping_review["execution"] == "codex-collaboration-task:/root/gawk_identity_remedy"
assert mapping_review["date"] == "2026-12-12"
assert mapping_review["execution"] != research["execution"]
assert mapping_review["artifact"] == "research/reviews/python-identity-obligation-mapping-2026-12-12.md"
mapping_report_bytes = (ROOT / mapping_review["artifact"]).read_bytes()
assert sha256(mapping_report_bytes).hexdigest() == mapping_review["artifact_sha256"]
assert KEY in mapping_report_bytes.decode("utf-8")

print("assessment path/key: exact")
print(f"selected claim/payload/source commit: exact; SHA-256 {claim_sha}")
print("source/dependency/phase acquisitions/retained receipts: exact and sequential")
print("current disposition: supported and independently reviewed")
print("separate obligation mapping review: exact retained report and digest")
print("This audit does not rerun full SCES qualification or grant release authorization.")
