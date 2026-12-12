# Scoped commercial and application relationships

`relationships-v1` records evidence-backed relationships concerning one Language Index language, dialect, or edition. It separates four questions that cannot be inferred from one another:

| Kind | Question answered by a selected claim |
| --- | --- |
| `commercial-implementation` | Which commercial product implements the scoped language? |
| `commercial-utilization` | Which organization, product, or system is documented using it, and in what role? |
| `documented-application` | What practical application has actually been documented? |
| `ecosystem-support` | What named library, runtime, compiler, tool, platform, or other artifact supports it? |

A feature indicating that a language *can express* an application does not establish that it has been used for it. Ecosystem support does not establish native semantics, a commercial deployment, or adoption prevalence. A documented use does not establish its extent. Quantitative extent belongs in [observations](OBSERVATIONS.md) under a precise metric and method.

## Records and scope

One record lives at `registry/relationships/<first-two-id-characters>/<opaque-id>.json`. Its immutable ID is independent of language and target names. It includes one exact SCES claim reference and at least one exact SCES source reference. A `period` has inclusive ISO dates, a declared `precision`, and a `basis`: a documented interval, a documented point, or a source snapshot. Year precision uses January 1 through December 31; month precision uses the first through last day of each month, including leap years; day precision uses the exact day boundaries. A `documented-point` covers exactly one declared precision bucket: a year, month, or day. The broad bounds do **not** assert an invented exact event day or continuous use throughout the bucket. A `source-snapshot` requires one exact day and dates the captured evidence; it does **not** assert that the relationship began or ended on that day. The validator rejects reversed intervals, noncanonical precision bounds, point records spanning buckets, and coarse or multi-day source snapshots. The claim scope preserves both period basis and precision so consumers cannot confuse a source snapshot with a use interval. An optional edition must have a local `edition-of` link to the subject. Application and industry IDs must resolve to the version 1 [ontology](ONTOLOGY.md). Their presence means the exact source supports those classifications, not that all use in a parent category is established.

`commercial-implementation` uses role `implements-language`, a product target, a commercial-context explanation, and optionally a separately admitted local implementation identity. `commercial-utilization` has a commercial-context explanation and a bounded role such as `develops-system`, `configures-system`, or `queries-system`. `documented-application` requires an application term and may name a user or deployment target when the evidence supports it. `ecosystem-support` names a supporting artifact and its documented version; an implementation identity can also serve as a local target. Application and industry fields are allowed only on utilization and documented-application records. Implementation and ecosystem support alone cannot assert a use domain or industry. The machine schema enumerates the roles and compatible target kinds. The explanation is part of the claim's exact value and still requires source evidence and independent SCES review.

## External identity status

An external target is one of:

- `provisional`: an HTTPS locator, label, intended owning index, and target kind. It has **no** canonical external ID or revision. It remains provisional even if its relationship claim is independently selected.
- `qualified`: an owning index, exact external ID and 40-character Git revision, release name and qualification-report SHA-256, an exact SCES source reference for that report, plus a separately selected `cross-index-relationship` claim that binds the same target on the language entity. The validator requires the source's captured SHA-256 to equal the named report digest and the source to be a dependency of the relationship claim. The upstream qualification must still be independently inspected before authoring this status; matching metadata alone cannot prove the external release's scientific validity.
- `local`: an existing supporting Language Index implementation identity. It is not an external identity.

The offline projection places selected facts with local, qualified, or no target in `selected_relationships`. Selected facts whose external target remains provisional go in `selected_with_provisional_targets`, which is **not** a canonical cross-index target list. Unselected records are excluded and counted separately. A qualified external target is rejected from projection if its exact cross-index claim is absent from the selected SCES payload. Neither an unselected claim nor a provisional locator is promoted by schema validation.

## Claim-to-output binding

The selected SCES claim must have subject `e-<language-id>`, predicate equal to the record kind, and value equal to the canonical JSON serialization of the whole relationship record without its `claim` field. The claim scope must match the record's period, basis, role, applicable ontology terms, target fingerprint, implementation identity, edition, and artifact version. Its source dependencies must include every exact `source_ref`. The relationship file's Git blob and every referenced application/industry term file, including its parent chain, must match the qualified report's frozen `source_commit`. A qualified external target additionally needs its selected cross-index claim, exact target revision scope, and entity edge.

The pinned SCES scope-value pattern permits hyphens. This contract nevertheless uses one canonical encoding for controlled ontology IDs and roles: `tools/relationships.py` maps hyphens to underscores for scope matching (`data-processing` becomes `data_processing`), while the record and claim value keep the exact original IDs. Controlled slugs cannot themselves contain underscores, so this conversion is unambiguous. Targets use a deterministic SHA-256 fingerprint of their complete canonical JSON; arbitrary artifact-version strings use a SHA-256 fingerprint. The original target and version remain in the exact claim value. This binds those values without pretending a provisional locator is an external ID.

`python -B tools/relationships.py validate` checks the schema, paths, entity and ontology references, periods, target status, duplicate scoped facts, and exact SCES record references without writing or qualifying anything. For a frozen, independently reviewed and authorized selection:

```text
python -B tools/relationships.py --policy <pinned-sces-checkout> build --output build/relationships.json
```

The build calls the pinned SCES validator through the existing Index API and requires at least one canonical selected relationship. Selected output requires the relationship and ontology schemas, relationship records, and referenced ontology terms to match their exact bytes at the report's frozen source commit. It then emits sorted deterministic JSON. Its claim-to-output mapping and exact digest still require approval in the release decision. No production relationship records are introduced by this contract; an empty structural catalog is not research closure or evidence of no commercial use.
