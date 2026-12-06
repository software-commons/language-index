# Pinned Linguist W3C crosswalk assessment (working draft)

Pinned catalog: `github-linguist/linguist` commit `cfd7a0113aa1efab99faeff38756f0ed4d48add8`, `lib/linguist/languages.yml`. The four row anchors are SPARQL L7310, XProc L9292, XQuery L9302, XSLT L9325. Exact catalog and sample acquisitions occurred in the primary research execution on 2026-12-06; separate review remains required before changing candidate dispositions.

| Lead | Catalog description | Same-commit sample | Narrow observation | Open limit |
| --- | --- | --- | --- | --- |
| SPARQL | `type: data`, `.sparql` and `.rq`, `application/sparql-query` | `samples/SPARQL/foaf.sparql`, `samples/SPARQL/string-matching.sparql` | Both contain SPARQL `SELECT` queries; the latter uses query forms such as `SERVICE` and `GROUP_CONCAT`. | No single edition declaration is present. Do not infer complete 1.1 coverage or semantics. |
| XProc | `type: programming`, `.xpl` and `.xproc` | `samples/XProc/xproc.xpl` | `p:declare-step` uses the XProc namespace and explicitly declares `version="1.0"`. | One sample does not establish all files classified as XProc use 1.0 or share every design feature. |
| XQuery | `type: programming`, XQuery extensions and editor modes | `samples/XQuery/xproc.xqm` | Sample explicitly declares `xquery version "3.0"`. | Do not infer the sample is XQuery 3.1. Crosswalk should link the language identity, with edition scope reserved. |
| XSLT | `type: programming`, alias `xsl`, `.xslt` and `.xsl` | `samples/XSLT/test.xslt` | `xsl:stylesheet` uses the XSLT namespace and explicitly declares `version="1.0"`. | Do not infer the sample is XSLT 3.0. Crosswalk should link the language identity, with edition scope reserved. |

## Reconciliation with preserved archive

The archive tip `aa5c90526eafda8d88f0156ddb4ac2b1ba5667ba` already has permanent XQuery `f4725ae8cc6c47d5b5d42ed4b4ce23c5`, XSLT `ac9dff4d9bf2463caace9c2d497613f5`, and SPARQL Query `98fbb4c232c54b8ba13606e6aa0dd787` entities. It selected the first two identity claims in rc20 and independently reviewed all three. The current local W3C successor branch minted conflicting IDs and must be rebuilt before a PR.

The archive's pinned grammar review held the aggregate XQuery row because `source.xq` delegates a JSONiq version header to `source.jsoniq`, and held SPARQL because the linked grammar spans Query and Update. Those earlier adverse findings survive the present sample inspection. The archived XSLT classifier lead was already canonical to the archived XSLT entity and should remain so. The fresh independent review supports a narrow XProc classifier link to the new XProc identity. Therefore the candidate action is: restore the archived XQuery/SPARQL holds and XSLT canonical record, and resolve XProc to its reviewed identity after the source closure qualifies. No classifier-wide edition, conformance, alias, or suffix guarantee follows.
