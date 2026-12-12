# Language Index ontology v1

This directory defines questions and controlled vocabulary for future qualified Language Index research. It does not assert that any particular language has a feature, is used for an application, serves an industry, or has a measured level of adoption. Canonical factual answers still require exact SCES claims, independent review, and an authorized release selection.

## Version and storage

`ontology/v1/planes.json` contains the assessment-plane vocabulary. Each other term is one JSON file at `ontology/v1/<collection>/<id>.json`. The collections are `features`, `applications`, `industries`, and `metrics`. The file's `id` must equal its filename without `.json`; `version` is `ontology-v1`. Term IDs remain stable within this ontology revision. A changed meaning requires a new versioned ontology decision and a migration of affected assessments, rather than silent reinterpretation of old claims. [The machine schema](../schemas/domain/ontology-v1.schema.json) describes individual records and the plane catalog.

The catalogs are authored index vocabulary. Their labels and definitions are not empirical claims about any language or source. A factual assertion introduced into a future ontology definition must itself have an exact qualified SCES binding. Parent links in the application and industry taxonomies express only a broader category. They do not infer use, prevalence, or qualification from a child to a parent or from a parent to a child.

## Feature questions

Feature records have a `domain`, a precise `definition`, an `assessment_question`, declared assessment `planes`, `scope_requirements`, and `exclusions`. A domain groups questions for navigation. It is not a factual feature assigned to a language. Each listed feature-plane combination is a mandatory investigation question for an admitted language, dialect, or edition; an investigator may close it as inapplicable only after checking the exact boundary. The planes cover textual syntax, structured data, declarative constraints, executable expressions, state transitions, compile-time transformations, runtime computation, hardware signals, and host embedding. A language may occupy several planes. A category or plane is never enough to infer feature support or absence.

Each feature must be assessed for an exact language, dialect, or edition and any material implementation, profile, configuration, platform, or date. The scope requirements in a term are prompts to investigate those dimensions; they do not assert that every language has such a dimension. When the dimension has no subject, the researcher records an independently checked inapplicability rationale. When the boundary is unclear, the question remains open. Silence in documentation cannot establish an unsupported capability.

The support vocabulary for a future evidence-backed feature projection is:

| Result | Meaning |
| --- | --- |
| `native` | The scoped language or edition itself defines the capability. |
| `conditional` | The language defines it only under stated conditions such as a profile, feature flag, or mode. |
| `implementation-extension` | A named implementation adds it beyond the scoped language definition. |
| `standard-library` | A facility is supplied by the specified standard library rather than the core language. |
| `external-ecosystem` | A separate library, framework, tool, or host supplies it. |
| `unsupported` | Applicable authority or a controlled observation establishes its bounded absence. |

`Inapplicable`, `unresolved`, and `not yet investigated` are distinct research states; they are not support results. A claim about one edition does not automatically carry to later editions or related languages. Continuity requires exact, independently reviewed evidence or a verified edition delta.

## Applications, industries, and commercial relationships

An application is a software task or system function. An industry is the economic sector of an organization or deployment. The same application can occur in several industries. A language can express an application without a documented deployment; a library can support an application without that support being native to the language; a documented deployment does not establish its prevalence.

Future records must keep `commercial-implementation` separate from `commercial-utilization`. The first relates a commercial product to the language or edition it implements. The second relates an organization, product, or system to the language it uses to develop, operate, configure, or query a commercial system. Each relationship needs a dated, scoped source and exact claim binding. A use record may refer to an application and industry term only where the evidence supports those particular classifications. An unresolved neighboring index target remains an explicitly provisional locator; it cannot be exported as a qualified canonical cross-index reference.

## Measurement definitions

A metric defines what object is counted, its unit, its source-frame denominator, and the scope required to interpret it. A survey respondent, person in an estimated population, repository, project, commit, organization, product, deployment, package, download event, and job listing are different units. Do not add or substitute them. Geographic and industry slices remain scoped instances of the original metric.

Metric records give `family`, `unit`, `counted_object`, `denominator`, `denominator_required`, `required_scope`, and `comparability`. A future observation must additionally identify its exact language or edition, period, geographic and population scope, value, applicable denominator and sample size, uncertainty where reported, original source revision, method revision, and limitations. Preserve observed measurements, source-reported estimates, derived estimates, and qualitative evidence as different classes. Missing values are missing, never zero. A platform-specific population remains platform scoped. Only a separately documented and independently reviewed method can combine observations across surveys, platforms, years, classifiers, or sources.

## Research closure and publication

The vocabulary is designed for a coverage ledger with one expected research obligation per applicable entity, dimension, term, and scope. `Unperformed` and `in-progress` are open states. `Established` is a supported, independently reviewed scoped finding, including an evidence-backed negative. `Inapplicable`, `disputed`, and `unavailable` can close an investigation only with an explicit rationale, adequate documented search, independent review, and a condition for reopening. They do not supply an affirmative language property. The coverage report must publish the expected denominator and each state count, separately from claim and entity counts.

The current SCES adoption and `registry-v1` release do not yet define qualified predicates or projections for the new feature, use, observation, and closure records. A governed adoption/schema/validator change and representative cohort qualification are required before these catalogs can be used as canonical factual output. The old release and its permanent identities must remain reproducible byte for byte.

The [proposed adoption manifest](../research/proposals/ontology-adoption-v1.json)
records candidate SCES predicates and required scope fields. It is not the active
`sces/adoption.json`; activating it before freezing and qualifying a successor
selection would invalidate the current release's exact input binding. Ontology
IDs use hyphens. The pinned SCES scope-value pattern permits hyphens, but this
contract chooses one canonical encoding for controlled IDs: future claim scopes
encode each `-` as `_` and retain the original ID in the
record and claim value. Ontology IDs never contain underscores, so the mapping
is reversible.
