"""Read-only exact-chain checks for four further Language Index identity obligations."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess


PARSER = argparse.ArgumentParser(description=__doc__)
PARSER.add_argument("--root", type=Path, default=Path.cwd())
ROOT = PARSER.parse_args().root.resolve()
ROWS = {
    "C": ("13ee7d49820d5273b393a252955956df", "iso-c-language-identity", 1),
    "Kotlin": ("02bc0d97091745e69afda5c289bd0755", "kotlin-language-identity", 1),
    "Visual Basic 6.0": ("073c83d7e2684a64a451652745b0d372", "visual-basic-6-edition-boundary", 1),
    "XML": ("0d39d78e7c474cc8b9f272d1ae8a24a7", "xml10-ed5-language-identity", 1),
}


def read(path):
    return json.loads(path.read_bytes())


def git_oid(commit, relative):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", f"{commit}:{relative}"], text=True
    ).strip()


selection = read(ROOT / "sces/publication.json")
release = selection["release"]
qualification = read(ROOT / f"sces/releases/{release}/qualification.json")
payload = read(ROOT / f"sces/releases/{release}/claims.json")
all_dispositions = [read(path) for path in (ROOT / "sces/records/disposition").glob("*.json")]
all_dependencies = [read(path) for path in (ROOT / "sces/records/dependency").glob("*.json")]

for name, (entity_id, claim_id, revision) in ROWS.items():
    key = f"entity:{entity_id}:profile:identity"
    key_digest = sha256(key.encode("utf-8")).hexdigest()
    entity_path = f"registry/entities/{entity_id[:2]}/{entity_id}.json"
    claim_path = f"sces/records/claim/{claim_id}--{revision}.json"
    entity = read(ROOT / entity_path)
    claim_bytes = (ROOT / claim_path).read_bytes()
    claim = json.loads(claim_bytes)
    ref = {"kind": "claim", "id": claim_id, "revision": revision}
    assert entity["identity_claim"] == ref
    assert entity["kind"] in {"language", "edition"} and entity["name"] == name
    assert claim["subject"] == "e-" + entity_id and claim["predicate"] == "identity-boundary"
    assert claim["value"] == json.dumps(
        {field: entity[field] for field in ("kind", "name", "state")},
        sort_keys=True, separators=(",", ":"),
    )
    assert ref in selection["claims"]
    selected = [item for item in payload if item["claim"]["id"] == claim_id]
    assert len(selected) == 1 and selected[0]["claim"] == claim
    assert git_oid(qualification["source_commit"], entity_path) == git_oid("HEAD", entity_path)
    assert git_oid(qualification["source_commit"], claim_path) == git_oid("HEAD", claim_path)
    claim_sha = sha256(claim_bytes).hexdigest()

    events = [e for e in all_dispositions if e.get("target") == ref]
    assert events
    disposition = max(events, key=lambda e: e["revision"])
    assert disposition["evidence"] == "supported"
    assert disposition["verification"] == "independently-reviewed"

    dependencies = [d for d in all_dependencies if d.get("claim") == ref]
    assert dependencies and all(d["relation"] == "support" for d in dependencies)
    phases = {}
    for phase in ("research", "review"):
        vr = disposition[phase]
        verification = read(ROOT / f"sces/records/verification/{vr['id']}--{vr['revision']}.json")
        assert verification["claim"] == ref and verification["claim_sha256"] == claim_sha
        assert verification["conclusion"] == "supported"
        trace = verification["run"]["trace"]
        artifact = (ROOT / trace["path"]).read_bytes()
        assert sha256(artifact).hexdigest() == trace["sha256"]
        receipts = [json.loads(line) for line in artifact.decode("utf-8").splitlines()]
        for dep in dependencies:
            dep_ref = {"kind": "dependency", "id": dep["id"], "revision": dep["revision"]}
            assert any(a["dependency"] == dep_ref for a in verification["acquisitions"])
            assert any(a["dependency"] == dep_ref and a["outcome"] == "supports" and
                       all(v == "pass" for v in a["checks"].values())
                       for a in verification["assessments"])
            source_ref = dep["basis"]
            if source_ref["kind"] != "source":
                continue
            source = read(ROOT / f"sces/records/source/{source_ref['id']}--{source_ref['revision']}.json")
            acquisitions = [a for a in verification["acquisitions"] if a["dependency"] == dep_ref]
            assert len(acquisitions) == 1
            acquisition = acquisitions[0]
            assert acquisition["source"] == source_ref
            assert acquisition["locator"] == source["locator"]
            assert acquisition["sha256"] == source["captured_sha256"]
            assert any(r.get("event") == "direct-inspection" and
                       r.get("capture") == acquisition["capture"] and
                       r.get("execution") == verification["run"]["execution"] and
                       r.get("sha256") == acquisition["sha256"] for r in receipts)
        phases[phase] = verification
    research_run = phases["research"]["run"]
    review_run = phases["review"]["run"]
    assert research_run["execution"] != review_run["execution"]
    assert datetime.fromisoformat(research_run["completed"].replace("Z", "+00:00")) < datetime.fromisoformat(
        review_run["started"].replace("Z", "+00:00"))

    print(json.dumps({
        "name": name,
        "key": key,
        "key_sha256": key_digest,
        "claim": f"{claim_id}--{revision}",
        "claim_sha256": claim_sha,
        "source_commit": qualification["source_commit"],
        "sources": [
            {"id": d["basis"]["id"], "locator": read(ROOT / f"sces/records/source/{d['basis']['id']}--{d['basis']['revision']}.json")["locator"],
             "sha256": read(ROOT / f"sces/records/source/{d['basis']['id']}--{d['basis']['revision']}.json")["captured_sha256"]}
            for d in dependencies if d["basis"]["kind"] == "source"
        ],
        "research": {"started": research_run["started"], "completed": research_run["completed"],
                     "trace_sha256": research_run["trace"]["sha256"]},
        "review": {"started": review_run["started"], "completed": review_run["completed"],
                   "trace_sha256": review_run["trace"]["sha256"]},
        "disposition": disposition["id"],
    }, sort_keys=True))

print("All four exact chains passed. This is not a fresh SCES qualification.")
