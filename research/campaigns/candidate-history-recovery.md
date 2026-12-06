# Archived qualification candidate history

The original [candidate-history manifest](../../sces/artifacts/candidate-history/manifest.json) and its rc1–rc5 bundles are immutable SCES artifacts. Each later recovery batch therefore has a new manifest and retains the exact selector, claims payload, and qualification report bytes from its original historical head. These are historical research candidates, not active releases or publication authorization.

| Batch | Manifest | Selected claims in last candidate | Status |
| --- | --- | ---: | --- |
| rc6–rc10 | [Exact manifest](../../sces/artifacts/candidate-history/manifests/rc6-rc10.json) | 415 | Staged from original archived Git blobs. |
| rc11–rc20 | PRs #28–#30 carry three separate manifests | 822 | Staged as immutable historical packages; protected integration pending. |

The rc20 release was pinned to source commit `cb96cf708da7a403fe79aadf4fcc23dad45fb4db` and added at `105db99c3be234756693100ef0749aedf3fc339b`. Pinned SCES and Registry validation pass at that exact release commit. The later archive tip added records and entities outside that qualification. Its rc20 selector must not be used as qualification of the later tree. PR #26 carries the completion inventory for the full archive tip.

The rc6–rc10 manifest records each original head, frozen source, selected claim count, and SHA-256 of all three assets. The copied assets were independently hashed against the manifest and the report's own selector and claims digests. PR #25 must integrate first through the configured merge queue so its archive ancestry remains reachable for historical reproduction.
