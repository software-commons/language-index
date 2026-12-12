# Scoped coverage v2 proposal

`python -B tools/scoped_coverage_v2.py` validates a guarded research-coverage
shape. It is separate from the v1 command and does not change the final 1.x
publication guard. The validator always returns `release_qualified: false`.
There are no production `research/coverage/v2` records in this branch, so the
command fails closed on the repository itself; synthetic tests exercise it.

The v2 inventory lives at `research/coverage/v2/inventory.json`. It must list
the exact structural census, separate discovery and research cutoffs, all
admitted language-like subject epoch rosters, all source frames and partitions,
all feature-frame applicability rosters, and one feature-assignment roster for
every subject epoch. Paths are sorted and exhaustive for their directories.
The schema is `schemas/domain/scoped-coverage-v2.schema.json`.

An epoch is a **research assessment window**, not a claim that an edition was
available or used throughout it. A non-edition subject retains an `unversioned`
parent window even when direct edition children have their own overlapping
windows. Each direct child has one exact named window. An edition entity has
one self window. The source frame span must fit inside the exact subject epoch,
and partitions tile the whole epoch through the declared cutoff. A provisional
earliest boundary is visible in the report and prevents `complete_shape`.
Search and later independent-review receipts, with exact local hashes, bind
the start and source-frame decisions; the validator does not determine whether
their date interpretation is scientifically correct.

A feature frame lists only the `(feature, plane)` pairs the exact source can
address, with locators and a distinct reviewed decision. The corresponding
assignment roster lists **every** ontology pair for that subject and epoch.
The frame lists and assignment lists must agree reciprocally, and each assigned
frame/pair needs one partition. An unassigned pair remains explicitly open; it
does not imply inapplicability or unsupported capability. Other supported
families still require source frames for every subject epoch before their shape
could be complete. Unsupported obligation families, open cells, open feature
assignments, missing epoch partitions, and provisional boundaries all keep
`complete_shape` false.

The code checks schema, canonical IDs and paths, exact source refs, artifact
bytes, receipt chronology, interval tiling, known missing waves, selected
claims and domain-record bindings. A final release additionally needs an
independent scientific source-roster challenge, complete population research,
frozen source-commit binding, all other obligation families, Atlas projection
qualification, protected review, and signed release authorization. No v2
shape result alone can satisfy those gates.
