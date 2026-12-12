# Scoped research coverage v1: first validator slice

Status: **shape validator only**. This contract is not a qualification report,
Atlas asset, publication decision, or declaration that the current inventory is
complete. The final 1.x guard in `tools/atlas_consumer.py` remains unconditional.
There is no production `research/coverage/v1` inventory in this change.

## Input and command

The entry point is `python tools/scoped_coverage.py --root PATH`. It reads only
repository-local files. The required root record is
`research/coverage/v1/inventory.json`; source frames are in
`research/coverage/v1/frames/<id>.json`; partitions are in
`research/coverage/v1/partitions/<first-two-hash-chars>/<hash>.json`. The
manifest lists every frame and partition path. Unlisted files in those trees,
missing files, duplicate JSON keys, linked files, and changed artifact bytes
fail validation. `schemas/domain/scoped-coverage-v1.schema.json` defines the
versioned record shapes. The Python validator supplies cross-record rules and
the family-specific scope checks.

The manifest lists exact admitted entity IDs, candidate IDs, and **every**
structural obligation key generated from the registry and ontology, in sorted
order. It declares the registry's discovery cutoff and a later, separately
declared v1 research cutoff. A partition ID is SHA-256 over the canonical JSON
object `{"key": key, "scope": scope}`. A cell ID is SHA-256 over
`{"partition": partition_id, "start": start, "end": end}`. Canonical JSON
uses UTF-8, sorted keys, no extra whitespace, and non-ASCII characters
unescaped. This fixes the path and identity of each declared scope and window.

Each source frame binds an exact local SCES source reference, publisher and
release text, dated source span, archive path, access limit, missing waves, and
separately retained inclusion search and review evidence. Execution evidence
uses exact UTC timestamps so a later independent review may occur on the same
day. A frame may produce zero selected observations. The validator currently
accepts four families:

| Family | Partition scope required in this slice |
| --- | --- |
| Metric | Exact frame, edition, counted unit, population, geography, industry, method revision, and observation class. The frame names a metric term. |
| Feature | Exact frame, edition, feature term, and assessment plane. |
| History | Exact frame and edition for the `profile:history` obligation. |
| Implementations | Exact frame, edition, named or provisional target, and implementation channel for `profile:implementations`. A population-search frame is mandatory, as are frames for known `implemented-by` targets. |

Unsupported obligation families are rejected if represented by a partition.
For represented keys, all declared relevant frames and admitted direct edition
entities must have partitions. An unversioned frame is allowed only when the
registry has no direct edition entities for the subject. A partition starts no
later than its frame's earliest dated material and continues without day gaps
or overlaps to the research cutoff. A terminal cell has a search artifact and
receipt, plus a distinct later review execution, countersearch, artifact, and
receipt. Every local artifact's SHA-256 is checked. `established` also requires
selected, currently supported and independently reviewed SCES claim revisions
whose subject, scoped period, edition, frame, and family fields match the cell.
Search and review entries may retain exact SCES execution IDs, including their
colon-separated rollout coordinates. Evidence may point to the original
`sces/artifacts/` trace path or to a `research/` artifact; the manifest and
partition records themselves remain under `research/coverage/v1/`.
Metric cells resolve an actual domain observation and method, compare their
unit, population, geography, industry, observation class and exact method
revision to the frame, then compare the claim to
`ObservationRegistry.observation_scope()` and the domain claim value. The
period is precision-prefixed, such as `year:1965.01.01:1965.12.31`.
Feature cells resolve an actual domain finding, compare its claim to
`features.expected_scope()`, and require the finding's explicit `period` to
equal the cell interval. Both use the SCES-compatible `source-frame` key. The
synthetic cross-contract tests validate those scopes against the exact scope
constraints from the pinned SCES schema at
`ab26f278422772f2d9e5d4dd016407d14372a710`.
An established cell cannot exceed its frame's dated source span or cross a
declared missing wave. An unavailable interval remains unavailable; it does
not become an observed zero.

## Meaning and remaining work

A successful result says `valid_shape: true` and `release_qualified: false`.
It reports represented obligations, missing supported obligations, unsupported
structural obligations, and outcome counts, including open cells.
`complete_shape` is true only if every structural obligation is supported and
represented and no cell is open. Because this slice rejects several obligation
families, production inventories cannot currently have `complete_shape: true`.
Feature frames currently apply to every feature and plane key for their
subject. A reviewed feature/plane applicability roster is needed before
source-first population to avoid unrelated frame-key pairs.
The current direct-edition roster also excludes a pre-edition unversioned
interval when a language has any admitted edition child. A reviewed edition
epoch roster is needed before an earliest-to-cutoff completeness declaration.
Even all-terminal represented cells do not imply complete v1 research. Existing
SCES claims generally lack the new frame and exact-period scope tokens, and
cannot be reused to close broad new
cells without correctly scoped revisions and independent review.

Before this could be used as a publication gate, the project must bind the
inventory, source frames, search and review receipts, schema, and validator to
an exact qualified source commit; verify authentic execution history and full
SCES qualification; freeze the domain observations, methods, findings and other
relationships to that same commit; enumerate other obligation families and
edition succession; project a digest-checked Atlas asset; and perform an
independent source-roster and earliest-boundary challenge. A machine check of
the declared roster cannot prove that an uncataloged archive or implementation
does not exist. No code in this slice relaxes the consumer's final 1.x guard.
