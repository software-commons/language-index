# SCES structural preflight

`tools/sces_preflight.py` reports every local JSON-schema and record-path issue it finds in `sces/records/source` and `sces/records/claim`. It loads the schema from the exact SCES policy commit `ab26f278422772f2d9e5d4dd016407d14372a710`, verifies the policy manifest and this index's adoption digest, and uses that schema's actual rules. The scope character pattern is not copied into this repository's tool.

Use a pinned policy checkout, such as the `policy` checkout supplied to the Domain workflow:

```sh
python -I -B tools/sces_preflight.py --all --policy-root ../policy
python -I -B tools/sces_preflight.py --changed --base HEAD --policy-root ../policy
```

`--all` is the default. `--changed` reads tracked worktree and index changes relative to `--base` (default `HEAD`) plus untracked source/claim files that Git does not ignore. Deleted paths are omitted because they have no JSON to check. To scan commits already in `HEAD`, supply their base commit explicitly; `--changed --base HEAD` only checks uncommitted work. The full `--all` scan remains the CI gate. `--root` selects another checkout; `--json` emits a machine-readable result. `SCES_POLICY_ROOT` can supply the policy checkout in place of `--policy-root`. The tool sets `GIT_OPTIONAL_LOCKS=0` for its read-only Git queries. It writes no files. Exit status is `0` for zero issues, `1` for structural issues, and `2` for a setup or policy-pin error.

The preflight checks JSON parsing, duplicate keys, the pinned source/claim schemas, and the `id--revision.json` path convention. It rejects a policy checkout whose manifest or schema bytes differ from the pinned Git commit and fails if a record directory cannot be traversed. It checks all matching records in one invocation and prints `path:field` for each violation. A 4 MiB per-record operational ceiling prevents a single oversized input from consuming excessive memory; a size-limit report is a preflight limitation, not an SCES invalidity verdict.

The preflight does **not** check source truth, authority, evidence admission, independent review, references, graph integrity, frozen history, selected inputs, or release qualification. Run the pinned SCES validator and Registry validation on the actual candidate merge. No preflight result qualifies a factual assertion or release.

On one Windows host, `--all` scanned the protected-main architecture checkout's 428 source/claim files with zero issues. `--changed --root ../language-index-recovery` scanned 149 newly staged source/claim files and reported **44** `scope.edition` pattern violations (23 claims and 21 sources) in **1.19 seconds**. This is a local observation, not a CI runtime guarantee. The staged files and the recovery clone were unchanged by the run.
