# Native Windows Reader test-ID qualification

Exact source `db37c4cf2f08225b1816f45d71a48ea87d556fa8` passed the bounded native qualification at sole-child control `01f34b81f0b2e881de2aaf26d21cfc56eb190455`. The control changes only `.github/workflows/res06-composed-source.yml`; it is not a release owner or an installed-wheel consumer.

## Actual original evidence

- Run **47546822244**, attempt **1**, job **145757193364**, Windows 2022 and CPython 3.11: all ten steps succeeded.
- Original artifact **15944585377**: **68,582 bytes**, **22 members**, SHA256 `1d111d299cea8c176f883f518650618c4e48b36148dee3a114e8595c0946eb25`. Its original ZIP bytes are retained verbatim inside this proof archive.
- Original995 content baseline: **70 PASS / 1 expected FAIL / 0 SKIP**, exact prior 71 node IDs and 570 original selected Git files.
- Current source: **130 unique PASS / 0 FAIL / 0 SKIP**. This includes all previously accepted 107 exact IDs and the entire 23-case Desk module.
- The same 23 Desk cases also passed through the original PowerShell `Tee-Object` route: **0.48 seconds** strict-driver time and **0.5575977 seconds** measured pipeline time. Main-suite Desk time was 0.44 seconds. The replay is not 23 additional unique cases.

## What changed

Only four explicit pytest IDs were added to the existing invalid-digest parametrization. The original parameter values, all assertions, all test bodies, and every other module AST node remain unchanged. The retained proof verifies an exact source-byte inverse after replacing the decorator and full AST equality after removing only the new `ids` keyword. It maps all four old IDs to their new labels, retaining payload and ID hashes. Nineteen other Desk IDs are unchanged. The million-character old ID appears only in the retained original artifact, never in the terminal output. The Reader runtime is byte-identical to accepted source 6bc.

The original Reader diagnostic 47542216371 remains **CANCELLED** after its isolated module 12 route stalled; its first 11 completed modules were separately admitted. This packet does not infer a pytest assertion outcome, an internal lock cause, or full Reader acceptance from that cancelled run. Earlier owner 995 and native 05c8 failures remain preserved in their historical proof packets.

## Verification and provenance

The packet includes original run, attempt-specific jobs, artifact API content, the decoded original terminal job log, the untouched original artifact ZIP, exact control/source pins, source and control reviews, genuine shallow checkout evidence, metadata proof inputs, and the original-only admission program and receipt. The program performs no product tests, network retrieval, wheel build, or outcome substitution. Its archived source records the local review environment and references historical original995 / accepted f5b inputs retained in the earlier proof packets.

One local reviewer assertion initially compared a regex tuple with the equivalent serialized JSON list. The failed local review log and the one-type correction are retained; no workflow, source, original API response, artifact, or test outcome changed. Native PowerShell was not available for local parsing; the successful original Windows PowerShell step supplies the actual execution evidence.

This closes the finite native content-and-Desk metadata source gate. It does not claim installed-wheel acceptance, full Reader acceptance, final owner success, private model acceptance, or a release.
