# Offline Software Atlas consumer contract

`atlas-consumer-v1` is a deterministic package format and read-only query API for an **already qualified** Language Index selection. It binds seven assets by SHA-256 in [one manifest](../schemas/domain/atlas-consumer-v1.schema.json): the qualified registry export, selected feature findings, selected empirical observations, selected commercial/application relationships, the [method and ontology definitions](../schemas/domain/atlas-definitions-v1.schema.json) needed to interpret them, the structural research coverage report, and frozen public SCES evidence metadata. The manifest records the release name, dataset version, and exact source commit. Consumers must obtain the manifest digest from the authorized release decision, then pass that digest to every query. Matching hashes prove package integrity relative to that digest; they do not by themselves perform scientific qualification or authorize publication.

The current protected bootstrap release contains none of the new selected v1 feature, observation, or commercial relationship records. It cannot produce a complete Atlas package. `tools/atlas_package.py` refuses an incomplete selection; a generated candidate under `build/` is never a published release merely because it was built. The current `registry-v1` export remains available through `tools/index.py` for its bounded qualified claims.

## Build a release candidate

After a successor release has adopted the v1 predicates, selected and independently reviewed the factual records, and passed the pinned SCES validator:

```text
python -I -B tools/atlas_package.py --policy ../policy --output-dir build/atlas/candidate
```

The builder calls the pinned SCES validator **once**, reuses its selected claim mapping for each domain projection, compares domain records and schemas with the frozen source commit, checks the complete coverage-ledger input sets and retained research receipts against that commit, and checks every public SCES record against it. The active publication selection may be later than the source commit, but it must list exactly the qualified report's claims. The builder writes canonical sorted JSON plus `manifest.json` and prints the manifest SHA-256. The exact manifest and all asset digests must be part of the separately authorized release decision. Every final `1.x` package (without a prerelease suffix) fails if the obligation report contains `unperformed`, `legacy-work`, or `investigating` work or lacks an explicit assessment for any expected obligation. The reader also **fails closed even when those structural counts are terminal** because the current obligation keys have no empirical research cutoff or source-frame/period inventory. A frozen, independently reviewed temporal-coverage contract and validator must be implemented before this final-release guard can be lifted; adding a field to a package is not an override. This is a mechanical closure check, not proof that the discovery boundary or individual assessments are scientifically adequate.

## Query offline

```text
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> validate
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> entity <permanent-id>
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> lookup <name-or-alias>
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> history <permanent-id>
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> definition method <method-id> --revision 1
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> features <permanent-id> --feature <feature-id>
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> observations <permanent-id> \
  --metric <metric-id> --start 2020-01-01 --end 2022-12-31
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> relationships <permanent-id>
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> provenance <claim-id> <revision>
python -I -B tools/atlas_consumer.py build/atlas/candidate/manifest.json \
  --manifest-sha256 <approved-64-digit-digest> coverage
```

Output is canonical JSON. `entity` returns the permanent identity and its selected claim bundles. `lookup` searches exact identity names and aliases without changing their canonical IDs. `history` returns selected history claims and related qualified identity records without inventing a timeline. `features` returns only exact selected findings for the requested subject and optional feature, plane, and edition. `observations` returns **recorded** periods intersecting the requested dates, sorted by period and ID. It never interpolates a missing year or converts a year bucket into an exact event day. Values retain their original metric, population, method, unit, geographic scope, uncertainty, and limitations. The `definitions.json` asset carries each selected observation's exact method revision and metric definition, plus selected application and industry terms and their parent definitions. `relationships` keeps selected records with provisional external locators in a separate `selected_with_provisional_targets` array; those locators are not qualified cross-index identities. `provenance` traverses source and premise dependencies and returns the selected claim bundle, linked evidence and review metadata, and the qualification report. An unselected premise is labeled archival, never qualified by its inclusion. The evidence catalog can include archival records not used in selected claims, and inclusion alone does not select a fact.

`coverage` returns the obligation ledger's exact denominator and states, with its research-status-only scope label. It does not equate selected claims, researched obligations, or known languages. A zero selected result for a particular query means no selected record in this package for that scope, not that the language lacks the capability, use, or observation.

## Compatibility and limits

The repository has no available local Software Atlas checkout, and a connected organization repository search found no Atlas repository on 2026-12-12. Representative offline integration fixtures and adversarial mismatch tests exercise the consumer contract; actual Atlas integration remains to be performed when its code or interface becomes available. The reader verifies manifest and asset bytes, release/source commit consistency, selected claim membership and canonical value, subject identity, evidence-reference coverage, provisional-target partition, and coverage arithmetic. It relies on the builder for domain schema and full scope, source, and premise binding checks, plus SCES and frozen-input validation; it relies on the separately approved manifest digest for authenticity. It does not independently retrieve source documents or reperform SCES review. The fixture rows in the tests exercise the offline binding behavior and are intentionally not production domain records.
