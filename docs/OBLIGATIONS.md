# V1 research obligations

The obligation ledger measures the work needed to investigate the declared language population against the [v1 ontology](../ontology/v1/planes.json). It is a research planning and closure tool. It does not turn a search result, a candidate disposition, or an assessment into a qualified SCES assertion.

Run from the repository root:

```text
python -B tools/obligations.py validate
python -B tools/obligations.py coverage
python -B tools/obligations.py list --status unperformed --family feature --limit 100
python -B tools/obligations.py list --status legacy-work --offset 100 --limit 100
```

Commands read the registry, ontology, SCES claim files, active selection, and optional assessment files without writing canonical inputs. Results are sorted JSON. `coverage` reports the exact denominator from the current candidate and entity registries and the current ontology. The discovery cutoff comes from the registry coverage snapshot. A changed ontology or newly admitted identity changes the denominator, so compare reports only with their exact repository revisions.

## Expected work

Every discovery candidate has one adjudication obligation, even if the candidate was excluded or linked to an entity. Every accepted entity has identity and kind-appropriate profile questions. Languages, dialects, and editions additionally receive one question for each declared feature-plane combination, application, industry, and metric. Every listed feature-plane combination must be investigated or explicitly closed as inapplicable for the exact subject; the plane list is not a language classification. The ledger does not infer feature applicability or support from an entity's kind, ancestry, or implementation. Investigators must resolve inapplicability with evidence. Edition questions may be satisfied using an exact, reviewed continuity claim; copying a parent answer without evidence does not close them.

The profile questions cover origin, creators, organizations, motivation, history, edition evolution, design, semantics, paradigms, computation, implementations, platforms, use, commercial implementation and utilization, adoption, ecosystem, interoperability, governance, licensing, lifecycle, and lineage. Families and supporting implementations receive narrower profile sets. A taxonomy term is an investigation question, not evidence that a language has that feature or use. A metric question asks whether a scoped observation is available; a missing historical period must remain missing. Applications and industries require demonstrated use, and absence of a use record does not establish nonuse.

Each key is stable within the identity and ontology revision:

```text
candidate:<candidate-id>:adjudication
entity:<entity-id>:profile:<dimension>
entity:<entity-id>:feature:<feature-id>:<assessment-plane-id>
entity:<entity-id>:application:<application-id>
entity:<entity-id>:industry:<industry-id>
entity:<entity-id>:metric:<metric-id>
```

## States and evidence

`unperformed` means the ledger has neither an explicit assessment nor a recognized legacy evidence hint for that question. It does not prove no one ever researched the subject. `legacy-work` means the existing registry or SCES records contain relevant work but no exact mapping to this v1 question. Both require an explicit assessment before closure. `investigating` records concrete work while the answer remains open. Terminal research states are `established`, `inapplicable`, `disputed`, and `unavailable`.

Store one assessment per key at `research/obligations/v1/<first-two-sha256-characters>/<sha256-of-key>.json`, using [the schema](../schemas/domain/obligation-v1.schema.json). The validator checks exact key membership, path, claim revisions and subject, search chronology, independent execution IDs, and retained search and review artifact bytes. Every terminal state requires retained search evidence and a separate independent review artifact. `established` and `inapplicable` additionally require exact claim references whose current SCES disposition is `supported` and `independently-reviewed`; an earlier supported event cannot override a later insufficient or invalidated event. Candidate claim references must occur in that candidate's evidence list. `disputed` and `unavailable` additionally require concrete reconsideration conditions. Each search event and review carries a repository-local receipt with a SHA-256 digest; it need not redistribute source material. An inaccessible original source is a search outcome, not an affirmative or negative language fact. An `investigating` record requires actual recorded work.

An established feature claim must bind the exact `scope.feature` and `scope.plane`, an application claim the exact `scope.application`, an industry claim the exact `scope.industry`, and a metric claim the exact `scope.metric`. The identity question uses the entity's exact `identity_claim`. Other established profile questions need `scope.dimension` equal to the profile name **and** a predicate allowed for that dimension by `PROFILE_PREDICATES` in `tools/obligations.py`; a documented application cannot stand in for language history, and commercial implementation and utilization remain distinct. Inapplicability requires an `investigation-outcome` claim scoped to the full obligation key; it is not a feature support value. Although the pinned SCES scope-value pattern permits hyphens, this contract compares values using the reversible canonical mapping `scope_token(id) = id.replace('-', '_')` for ontology term IDs, plane IDs, profile dimensions, and full obligation keys. Ontology IDs contain no underscores. For example, `implementation-extension` maps to `implementation_extension`. The predicate table blocks obvious cross-family substitutions. A matching predicate cannot prove complete investigation of a profile; terminal search and independent review remain necessary. Licensing relationships need a typed target contract before a cross-index relationship can establish that profile.

The active selection membership count shows how many explicit assessments refer only to claims in `sces/publication.json`. Membership is **not** an SCES qualification check. The local disposition check reads the latest immutable event for each exact claim revision; the pinned SCES validator remains responsible for the complete source, dependency, execution, and event-chain contract. Before a v1 release, run that validator and the domain validators, inspect the independent research and review receipts, and verify that every factual output and completeness assertion is covered by the exact authorized release. Preserve searches, conflicting findings, and past assessments in Git history when updating an obligation. A terminal research state may need revision after new evidence or an ontology change.

A candidate adjudication can be `established` only after its ledger disposition is
resolved and an exact linked `identity-boundary` claim addresses that candidate
or its accepted entity. A candidate cannot close as `inapplicable`; unresolved
adjudication remains open or, after adequate documented investigation and
independent review, records disputed or unavailable status.

The generated denominator is a declared finite set of questions under the current ontology and discovery boundary. It is not proof that the commercial language universe is closed. In particular, one `entity:<id>:metric:<term>` key does not enumerate historical survey waves, source frames, or periods, and `discovery_cutoff` is not a v1 empirical research cutoff. A final 1.x package remains blocked until a separately frozen, independently reviewed temporal research-window and source-frame inventory is implemented and validated; the current 22,199-key structural denominator cannot alone establish earliest-to-cutoff coverage. Independent supplementary discovery, source-pathway coverage analysis, and review of every unresolved candidate remain necessary for a defensible v1 completion declaration.
