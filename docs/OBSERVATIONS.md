# Empirical observations

The `observations-v1` contract represents individual measurements, not a language
popularity score. A metric definition in `ontology/v1/metrics/` fixes the counted
object, unit, denominator requirement, and fields needed to interpret a value.
Method changes that affect comparability require a new method revision and a
reviewed comparability decision. Missing periods have no zero-valued placeholder.

An observation is stored at
`registry/observations/<first-two-id-characters>/<id>.json`. Its opaque ID and
path remain stable. It names one language identity, a metric, a bounded period,
geography, population, exact method revision, exact SCES source and claim
revisions, value, uncertainty, limitations, and any derived inputs. A source
reported count is distinct from a source reported estimate, a direct controlled
observation, and an independently derived estimate. Values are nonnegative
decimal strings; counts of repositories, people, listings, deployments, and
downloads cannot be exchanged or summed merely because they mention the same
language.

`period.precision` is `year`, `month`, or `day`. The stored `start` and `end`
dates are inclusive bucket bounds, not claims that an event occurred on those
days. A yearly period must start on January 1 and end on December 31; a monthly
period must start on the first and end on the actual last day of a month,
including leap years. Periods may span multiple whole years or months. The SCES
`period` scope token includes precision and both bounds, such as
`year:2026.01.01:2026.12.31`. A source reporting only 2026 therefore needs no
invented event date.

Co-occurrence observations additionally identify a distinct canonical
`co_subject` language, dialect, or edition. The two IDs form a sorted
`language-pair` scope value; an unverified free-text language name cannot stand
in for that second identity.

Method records live at `research/methods/<id>--<revision>.json`. Record the source
corpus, population, classifier, filters, counting algorithm, denominator,
structured scope, limitations, and exact SCES source revisions. Fields required
by a metric definition must appear in the observation period/population/
geography or the structured observation/method scope. Base, method, and
observation scope fields must not conflict. A derived estimate also
needs input observation IDs, an exact Git commit, repository-local `code_path`,
and `code_sha256`. Validation checks that the path stays under `research/` or
`tools/`, is a regular nonlinked file, has the recorded bytes, and has those
same bytes at the named code commit. It reads the code but never executes it.
Both executions must
independently inspect the evidence and recompute a derivation where feasible,
as required by SCES; schema validation alone does not establish this review.

`python -B tools/observations.py validate` checks record schemas, stable paths,
referential integrity, dates, units, denominators, uncertainty intervals,
method/source consistency, required metric scope, and derivation cycles. It
performs no source acquisition and makes no qualification claim. The schema is
[`observations-v1.schema.json`](../schemas/domain/observations-v1.schema.json).
With `--policy <pinned-sces-checkout>`, the same read-only command also checks
that every actively selected `empirical-observation` claim maps to exactly
one observation with its exact canonical value and scope, selected support
sources, and frozen method and domain bytes. Domain CI uses this mode.

For canonical output, the observation's selected SCES claim must have subject
`e-<language-id>`, predicate `empirical-observation`, and a value equal to the
canonical JSON serialization of the observation record without its `claim`
field. Its scope must match the metric, method revision, period, geography, and
population, observation class, optional edition and industry, and every method
and observation scope field. Its dependencies must include the exact source
revisions named by both the observation and its method. A derived observation additionally needs each input observation in
the same selected release, with its exact claim as a direct SCES `premise`
dependency. The selected method file and observation file, plus the observation
and ontology schemas, must match their exact bytes at the frozen source commit. Derived code must also match its bytes
at that source commit. The referenced metric and optional industry definition
files, including every industry parent, must match that commit as well.
The pinned SCES scope-value pattern permits hyphens, but this contract
canonically replaces `-` with `_` for controlled ontology IDs in claim scopes.
The mapping is reversible because ontology IDs never contain underscores. Record values retain the exact
ontology IDs.
SCES-qualified export requires at least one selected observation meeting those
bindings, with a count of provisional records excluded from the payload:

```text
python -B tools/observations.py --policy <pinned-sces-checkout> build --output build/observations.json
```

The release decision must approve this claim-to-output mapping and exact asset
digest before the file may be published as a canonical consumer artifact. The
current repository has no empirical observations; an empty structural result is
not evidence of a complete time series or a completed v1 investigation.
