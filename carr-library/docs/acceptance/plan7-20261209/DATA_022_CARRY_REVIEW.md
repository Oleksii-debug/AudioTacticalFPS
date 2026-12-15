# Elected B recording/import-attempt correction and scoped carry

## Exact source review

**PASS — source review, both-OS primary qualification and scoped carry.**
Exact source **022e598a19a44ef1788699c95c238a03999c5e87**, normal parent
**a5d3ada526df9b6403d79a752c354e371e3414e3**, repository tree
**d4312f4397aba250cb605206da804a27b7d12400**, production source tree
**9221a5e106fa5271fd03966952088f4ab208ec0a**.

The [exact a5→022 comparison](https://github.com/Oleksii-debug/AudioTacticalFPS/compare/a5d3ada526df9b6403d79a752c354e371e3414e3...022e598a19a44ef1788699c95c238a03999c5e87)
contains four paths: two existing production modules, one seven-case storage
module and additive selectors/counts in the existing source workflow. The native
host, journey, UI, observer, model adapters and all other production paths are
unchanged. This independent review read the complete relevant canonical
contracts and the exact new source/test contents; it did not reimplement or
execute the product.

## Completed recordings stay coupled

Canonical `audio/recording_backup.py` accepts completed
`state/studio/recordings/<32hex>.wav` and `.json` files, as well as a bounded
pending capture directory. The old merger's five-part minimum excluded valid
four-part completed files. Current `backup_merge.py` blob
**bdea6fac065120c3276d2e6d3a43f85ba5919cc7** calls the existing canonical
`backup._recording_path()` admission and groups the final WAV/JSON pair by their
shared stem. Pending capture paths keep their exact previous directory owner.

This closes a real supported-producer gap while retaining the closed ownership
map. It does not admit a generic arbitrary-file namespace. Selected audio and
receipt cannot come from opposing choices. Both completed alternatives, an
independent recording on each side, an unverified final original and unfinished
capture bytes are preserved according to their existing canonical state rules.
The losing selected-pair alternative remains in authenticated merge history.

## Immutable import attempts are blocked in preview

Canonical storage declares both primary `revision` identity and
`UNIQUE(request_id,attempt)`, with both alternate-key fields constrained to
32-character hexadecimal text. The existing revision comparison could miss
different revisions sharing one alternate pair and leave a late safe SQLite
refusal. Current `backup_merge_catalog.py` blob
**0d7fe9e86df52a76c183c5a99d07453d037f200e** adds one streamed `paired()` scan over
that exact second key. It uses existing cancellation checks and conflict bounds.

Only the same request-and-attempt pair with different revisions produces the
new immutable blocker. The localized existing immutable-reason route, source
context and both exact row digests/previews remain available to the review UI.
Distinct requests, distinct attempts and identical shared revisions remain
compatible. No identity remapping, publication write or history-writing method
changes.

## Actual existing source qualification

The seven new cases use genuine create/verify snapshot, preview, merge, backup
again, independent restore and reopen. Three cases distinguish identical and
different request/attempt pairs. Two choose opposing completed-recording
versions; two retain the existing coupled imported-reader/session behavior.
They assert both inputs and original libraries remain byte-identical, unresolved
or blocked decisions create no destination, selected and losing bytes remain
exact, and no devices, workers, synthesis or external process start. The
workflow has 19 unique complete selectors, exactly the 19 declared strict module
results, summing to 285; the original assertions remain required.

Primary [run 48341236812](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48341236812):

| System | Primary job | Actual primary result |
| --- | --- | --- |
| Ubuntu 24.04 | 148435963687 | 19 complete modules / 285 PASS / 0 FAIL / 0 SKIP; exact 559 source hashes verified |
| Windows 2022 | 148435964820 | 19 complete modules / 285 PASS / 0 FAIL / 0 SKIP; exact 559 source hashes verified |

Linux artifact **16303607762**, 35,294 bytes, SHA256
**4de2c208b14b5f95d4d64caa0c0215c414f2c74fab55d2e68d70f891364cd2e4**;
Windows artifact **16303574645**, 35,603 bytes, SHA256
**a3606209efc2a491616578712a1a208db489f646d36c198e2279040ead134724**.
Both archives were independently downloaded and checked against their published
digests and ZIP integrity. Exact tested-commit/source-tree, all 559 inventory
source hashes on each OS, every full suite and both strict result JSONs agree.
`verify_data_022.py` actually completed with `PASS_BOTH_OS`; the verified primary
scope is recorded in `DATA_022_SOURCE_REVIEW.json`. The Windows new seven-case
module took 67.33 seconds; the full four-case typed union also passed, taking
295.64 seconds. No slow case was skipped or reclassified.

## Carry of the already accepted actual graphs

The a5 actual EN/UK native fixture is unchanged. It has no completed-recording
choice and no contradictory alternate import-publication key, so these two new
branches do not alter its executed decisions or data output. Its independently
accepted primary source, nine actual speech assertions, full history/open
checks and normal retirement remain attributed to a5. Automatic native 022 also
completed both jobs successfully in run 48341236583; this review does not promote
those workflow conclusions into a second artifact acceptance or require a new
manual native run.

The parent's independently verified genuine retained-model graph at
**e5a135a5f51c7272051a21c65957ed278a4c89f5**, published receipt
**27709914fcb092a9c3e627370e978da9ac21d2ef**, is already carried to a5 in
`PR3690_GENUINE_GRAPH_CARRY.md/.json`. Its recorded original catalog contains
one shared `import_publication` row; the authored branch only adds ordinary
text/research records. Both identical publication rows therefore take the new
same-revision continuation, producing no blocker. Previously admitted canonical
pending recording paths retain their existing owner; final pair ownership adds
the newly covered producer form without removing those paths. No selected
model, stored result, original source, history-publication or restored-authority
path changes in 022.

No inference, transport or worker replay was started by this carry review. The
later elected provider-history/result component and preference composition
retain their own explicit ownership and immutable-definition integration
requirements. This narrow leaf neither invents their membership nor marks the
entire original Plan 7 complete.
