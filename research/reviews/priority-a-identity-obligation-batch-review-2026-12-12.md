# Priority A identity obligation mapping: independent batch review

**Status:** research review of seven proposed `obligation-v1` identity mappings; no obligation assessment was added or closed here. This document is portable under `research/reviews/` in a standalone Language Index clone. All repository paths below are relative to that clone's root.

**Review provenance:** `/root/gawk_identity_remedy` checked the exact record chains for all seven keys and directly reinspected Lua, Rust, SQL, Ada, Haskell, and Java. Its separate subreview task `/root/gawk_identity_remedy/identity_sources` independently assessed Ada, Go, Haskell, and Java and directly reopened their official sources. The subreviewer reported completion at observed `2026-12-12T10:01:52Z`; the coordinating reviewer observed `2026-12-12T10:04:28Z` after the seven-chain check. These collaboration task names identify this review activity; no new SCES harness execution ID, acquisition marker, verification, or disposition is claimed. The historical SCES execution times below come from retained records.

## Method and common result

I independently recomputed each proposed key's SHA-256 path, compared the accepted entity's exact `identity_claim` to the referenced claim, compared the claim's canonical `kind/name/state` value and subject to that entity, verified active selection and release payload equality, and compared entity and claim Git blob IDs at frozen source commit `7b067f2c5b20c9e2c9a7b9bda686b3e1de6656e3` and the pilot head. The exact checks passed at pilot commits `98a98389b5c84a653f163d74f1d057a97b4e6689` and `ba69df522b323e136a4a91cb35f8431f111a1eed`. For every key, the latest disposition is `supported/independently-reviewed`; the two verification records have the exact claim byte hash, all six support checks, distinct ordered executions, digest-matching retained JSONL traces, and matching `direct-inspection` events for their source dependency. All seven exact chains passed the read-only reproducibility script. The existing SCES research/review executions did not review the later ontology keys; this batch review does.

`active` is the accepted Language Index entity's lifecycle value in the frozen selected registry. None of the external sources is taken to establish current compiler maintenance, release support, or activity. Each conclusion below establishes **only** `profile:identity` for its named, source-bounded language. It does not close the separate `classification` profile or any technical, use, metric, candidate, or temporal-coverage question.

## Per-key exact findings

### Ada

- **Key:** `entity:c2c391348e21405e8fedb444cdb27565:profile:identity`; path SHA-256 `5cf1a691161312c200840194dfeb88f7b9f4645369e0727d06de5525b2cc16aa`.
- **Selected claim:** `ada2022-language-identity--2`, SHA-256 `1337d5f03572e5ee5bfc918a1671df626e7ef157b73f2ab7fd8c8f9a4cbdb064`; current disposition `correction-ada-ada2022-language-identity-r2--1`.
- **Pinned source:** `ada2022-rm-scope--1`, [Ada 2022 RM §1.1](https://www.adaic.org/resources/add_content/standards/22rm/html/RM-1-1.html), 6,755 bytes, fresh SHA-256 `e7ed3746b42223d04a01b706bc3d11804efd4de2d46c29c08a66c37261cb852c`, matching the source record and both historical acquisitions. The subreviewer also inspected the same publisher/edition's PDF when the HTML was initially inaccessible; the coordinating reviewer later directly fetched, hashed, and inspected the **exact** HTML.
- **Finding and challenge:** the scope clause identifies programs in Ada as the manual's subject and states a portability purpose. It supports the language identity, not a compiler identity, concrete operating-environment portability, or release support. The active field is the selected index classification. **Mapping suitable at this scope.**

### Go

- **Key:** `entity:4c6a381715b14acb9906b57efe7bdef2:profile:identity`; path SHA-256 `303a69009e2ec218896f05ae96158663ed83a0f327b3a630f2dbae92562efc44`.
- **Selected claim:** `go123-language-identity--1`, SHA-256 `94d4ee461790be972318fdc7c18faa3a089d0dc45f2d03b37b4225dd436bf0d7`; current disposition `reference-go-go123-language-identity-r1--1`.
- **Pinned source:** `go-123-readme--1`, [Go README at release commit](https://github.com/golang/go/blob/6885bad7dd86880be6929c02085e5c7a67ff2887/README.md), 1,454 bytes, fresh SHA-256 `8247b7c5de1e74854aac1a08aa5894444d1d33b4045c70d5cc3367ad0e25c3f3`, matching the source record and historical acquisitions. The subreviewer obtained the full pinned file via GitHub connector.
- **Finding and challenge:** the README names Go as a programming language; its binary distribution and installation material describes separate artifacts. The claim is bounded to that pinned go1.23.0 source revision and does not establish current toolchain or release support. **Mapping suitable at this scope.**

### Haskell

- **Key:** `entity:59d11959b37e48ac93b9a1c9b3495541:profile:identity`; path SHA-256 `913ba0141a592ca1c732682b37ee8f513de44092691386ec12b93319440afa5e`.
- **Selected claim:** `haskell2010-language-identity--1`, SHA-256 `8bfd182f1aa57ae97fef5fc1a89b9549acb771123b17331d11de9f8951fccf92`; current disposition `reference-haskell-haskell2010-language-identity-r1--1`.
- **Pinned source:** `haskell2010-intro--1`, [Haskell 2010 Language Report chapter 1](https://www.haskell.org/onlinereport/haskell2010/haskellch1.html), 10,648 bytes, fresh SHA-256 `a455755512429c39ae2e4cbfbbf2c7eab93ec98a9cef6a5f86a4f08e7fdbefb1`, matching the source record and historical acquisitions. The subreviewer read the exact page; the coordinating reviewer separately recomputed its raw-byte digest.
- **Finding and challenge:** the report names the language and separates its program meaning from compilation and interpretation choices. It does not select GHC, a later extension, or a support state as the language's identity. The conclusion is edition-bounded. **Mapping suitable at this scope.**

### Java

- **Key:** `entity:1a760a9d627b4be79f68ce795485a4f8:profile:identity`; path SHA-256 `0b2a52bef49e3e80667279fb8187fa65d6a292b4ec0a0e00c58f5b21c7f80598`.
- **Selected claim:** `java-se21-jls-language-identity--1`, SHA-256 `e90aef2938ca57a50d4abcb17fa886d8b54a1910eb08ea75d20eb6cc2302ce86`; current disposition `java-identity-r3-proof-java-se21-jls-language-identity-r1--1`.
- **Pinned source:** `java-se21-jls-introduction--2`, [Java SE 21 JLS chapter 1](https://docs.oracle.com/javase/specs/jls/se21/html/jls-1.html), 51,361 bytes, fresh SHA-256 `6781977deb9c33f1eb4af0b972cc454df137c1cfcd31743fc97c00ba9159f299`, matching the source record and historical acquisitions. The subreviewer opened the exact page; the coordinating reviewer separately recomputed its raw-byte digest.
- **Finding and challenge:** the introductory language identification is distinct from the JVM bytecode target, JDK tools, and platform API. This descriptive identity claim neither imposes a conformance obligation nor establishes implementation behavior. It is bounded to the SE 21 specification. **Mapping suitable at this scope.**

### Lua

- **Key:** `entity:002e17249d79451892f420427051a56d:profile:identity`; path SHA-256 `6c9f6e2e54330541a791fbfea2525e0feb466d6e18fce0cfcb92ffbcda0cd1f4`.
- **Selected claim:** `lua54-language-identity--1`, SHA-256 `6e8ea9e713a75cf55b282401d09874a2b83c6a9cc1ead75df6c22baf815a0f14`; current disposition `reference-lua-lua54-language-identity-r1--1`.
- **Pinned source:** `lua54-manual--1`, [Lua 5.4 Reference Manual §1](https://www.lua.org/manual/5.4/manual.html), 364,567 bytes, fresh SHA-256 `139df56e1fad429aa336fff43392e929bea3aa32372ca3026c45156d5ffdae86`, matching the source record and historical acquisitions. The coordinating reviewer directly fetched and hashed the publisher response and inspected the introduction.
- **Finding and challenge:** the manual describes Lua as the language and separately names the Lua library and lower-case `lua` host interpreter. Embedded and standalone use do not create two language identities. The claim does not classify LuaJIT or host APIs. **Mapping suitable at this scope.**

### Rust

- **Key:** `entity:6a3719392c5d4f2eab5329d10fa70754:profile:identity`; path SHA-256 `8dafa53fab50e336204223e2031918598a4169aca08d626a1be85ae3b58fc80f`.
- **Selected claim:** `rust-language-identity--1`, SHA-256 `cc45ef633799a0a4cbe5cbffb91d311e61e92866cfaf47a069656d5f9f60dbb7`; current disposition `wider-rust-rust-language-identity-r1--1`.
- **Pinned source:** `rust-reference-intro--1`, [Rust Reference introduction at pinned commit](https://github.com/rust-lang/reference/blob/c9cc32825b03fc206d9c6fe73e9ca6a2f3576d6c/src/introduction.md), 7,780 bytes, fresh SHA-256 `b1a3a55ef35472cab5fdf4f526cfa9e254cd786176c62c38f2ec4791eba569fd`, matching the source record and historical acquisitions. The coordinating reviewer obtained the full file via GitHub connector, recomputed its digest, and read the cited lines.
- **Finding and challenge:** the introduction names Rust as the programming language and identifies `rustc`, Cargo, and standard-library documentation as distinct subjects. It does not qualify compiler behavior, stable target support, or current release cadence. The claim is pinned to the cited reference revision. **Mapping suitable at this scope.**

### SQL

- **Key:** `entity:b97a2dbaf9d644488c87e934193b55ff:profile:identity`; path SHA-256 `fff27faab55214dc6bbd12fcc6c7f516fcf200f2f5749664ca9ca0d2314538a1`.
- **Selected claim:** `sql-language-identity--1`, SHA-256 `e211c3910fc4a01beaecc53c0237fa7e5ce01bcce37620519da623fc8885d620`; current disposition `dialect-sql-sql-language-identity-r1--1`.
- **Pinned source:** `iso-sql-2023-framework-preview--1`, [ISO/IEC 9075-1:2023 public preview, cover and Clause 1](https://cdn.standards.iteh.ai/sist-preview/76583/937e2166ff594619a4fc86cdde8cade3/ISO-IEC-9075-1-2023.pdf), 1,507,244 bytes, fresh SHA-256 `97133eab7e6b53b57868e29a062bd8e6796e184249ca0882107cd14310054cb1`, matching the source record and historical acquisitions. The coordinating reviewer directly fetched and hashed the PDF and inspected its cover and Clause 1 in the rendered text. No copyrighted source copy is retained in this packet.
- **Finding and challenge:** the cover identifies SQL as a database language; Clause 1 distinguishes the SQL grammar and processing rules from an SQL implementation. This supports the standard language identity, not a vendor dialect, database engine, particular edition's detailed semantics, or a conformance claim. The separately cataloged corrigendum is outside this bounded identity finding. **Mapping suitable at this scope.**

## Historical verification windows and trace hashes

All times UTC on **2026-11-23**. `R` and `V` are the original SCES research and later independent-review execution windows; the two digest columns are SHA-256 of their retained JSONL trace files under `sces/artifacts/`. Each window's exact source acquisition is inside its corresponding trace, matched by the read-only audit.

| Key | R start–complete | R trace SHA-256 | V start–complete | V trace SHA-256 |
| --- | --- | --- | --- | --- |
| Ada | 05:32:34–05:37:30 | `49685dc78240102119fab7a21a218ae8d091f7f87cee60c9187157cde772d433` | 05:38:07–05:42:17 | `b135f242c3ef262ab2e3d3c50c97ed870db88e40e8fa8f824f9a5c98aae6bd9b` |
| Go | 05:04:00–05:12:57 | `cd4f88a5a1bd27aef65b8d8c19f9b85ebe04a6519137fd930b26220ccb0e0152` | 05:13:36–05:22:45 | `287d983b96c30348b69aca58558dddefa6298f3fb0f172fe67c6c75063596340` |
| Haskell | 05:04:00–05:12:57 | `cd4f88a5a1bd27aef65b8d8c19f9b85ebe04a6519137fd930b26220ccb0e0152` | 05:13:36–05:22:45 | `287d983b96c30348b69aca58558dddefa6298f3fb0f172fe67c6c75063596340` |
| Java | 08:33:01–08:35:51 | `bf15ade1bf7e7ff146161804f68c26f0299bafbb3aa49a89650aa8b4cc7c23ee` | 08:36:00–08:38:34 | `3fdd12b359865a166e28555dc1d82a56f6e67558a1a27a72daf58e902a1121eb` |
| Lua | 05:04:00–05:12:57 | `cd4f88a5a1bd27aef65b8d8c19f9b85ebe04a6519137fd930b26220ccb0e0152` | 05:13:36–05:22:45 | `287d983b96c30348b69aca58558dddefa6298f3fb0f172fe67c6c75063596340` |
| Rust | 05:18:08–05:25:05 | `a17db0c2ec72ed29fe49505d1955a6ba99f99b10fb6a9509d2bb93831fe0b1f1` | 05:25:16–05:32:18 | `fe4a428fcb218287aeed2a70a00a5ca731155d1a1b9c1eb6e410564800380282` |
| SQL | 05:32:40–05:40:07 | `34c57a340f7c1f509dabc1c9789d7b4f5d2ad8efc19799b0b140460404a88f87` | 05:40:13–05:45:34 | `fbfae435640700ae31b7d743ea23e8bb1bdd6c364cba1146fc01eea1bf5553c6` |

## Disposition and reproduction boundary

The seven keys have enough exact, source-bounded evidence for **proposed** `established` identity assessments with separate search and mapping-review artifacts. No key has a material contrary identity finding or unresolved source-byte mismatch in this pass. Each assessment still needs its own exact `obligation-v1` record and a retained link to this review. Do not present this report as new SCES verification, a revised source disposition, protected integration, or release approval. The existing active release selection is a bounded cohort; seven identity mappings do not establish final v1 completeness.

To reproduce the mechanical checks in a standalone clone, place `priority-a-identity-repro.py` under `research/reviews/` and run `python -B research/reviews/priority-a-identity-repro.py` from the repository root. The script reads only the registry, SCES records and artifacts, selection, release payload, and Git source commit; it reports all seven exact keys and their hashes. It does not retrieve public sources or run the full pinned SCES validator. The direct source inspections and byte hashes above were separately performed in this review activity.
