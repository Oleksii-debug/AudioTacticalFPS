# Retained actual native failure at 39c97333

**Overall native result: FAIL, preserved.** The status accessibility correction
works in both locales, but the complete merge journey has not passed this run.
No additional execution was performed for this independent review.

Exact source: `39c973331c9f4fd9b20050aba0ad95fa3a73a0d0`.
Primary [run48336550716](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48336550716):

| Locale | Job | Artifact | Independently verified ZIP SHA256 |
| --- | --- | --- | --- |
| EN | 148419090420 | 16300234228 | `46751e424f9568a9ffce7a35f348dbb72e83c96363a84c369b2cf0f986038848` |
| UK | 148419091168 | 16300863044 | `a398775c8ceddaa228b4afb6150ad35fd698f4271f779e144eb1ead980dcbee4` |

Both primary archives, their final/partial reports, raw observer transcripts,
NVDA logs and workflow/process outcomes were read. `verify_failure.py` actually
rechecks the hashes and exact claims recorded in `pr3690-native-39c-independent-verification.json`.

Each locale reaches 502 observed checks, 32 merge checks and eight actual
eSpeak speech assertions. The new multiline status is reached through ordinary
Tab and spoken with unresolved 0/2, then selected 1/2 and 2/2. Cancellation leaves
the inputs unchanged and produces no destination; the second preview retains
the same two conflicts. The opposite explicit decisions are observed: catalog
second and saved reading component first.

The exact owned completion dialog and its untouched default negative button
are already observed, with `focus_moved_by_probe=false`:

| Locale | Product PID | NVDA PID | Completion HWND | Default button HWND |
| --- | --- | --- | --- | --- |
| EN | 6368 | 4940 | 1049538 | 1049608 |
| UK | 1872 | 6304 | 787406 | 1442724 |

EN observer 1070 and UK 1041 are genuine `synth_speech` for the completion title
and lengthy disclosure, including the destination and full history checksum.
EN 1072 and UK 1043 are only `generated_speech` for the exact focused negative
button. There is no subsequent button `synth_speech` before the existing 20-second
deadline. The NVDA logs independently show the two speech requests in this
order. This supports a queued button announcement behind the long disclosure;
it does not establish a missing button, wrong default focus or lost selected
data. Generated speech is not counted as synthesized output.

Both fail with `TimeoutError: actual NVDA merge completion and default Open
later`, then `Failed native probe could not complete owned retirement.` The
failure receipt exists and the process exits 1. The workflow's owned endpoint
cleanup succeeds, but normal NVDA shutdown, the final merge capture receipt and
the final complete loaded-module inventory are absent. An incomplete merge WAV
file is not promoted to complete capture acceptance. The earlier completed
connections WAV and raw PCM hashes were independently checked against its own
closed-resource receipt.

The existing native owner is preparing the sole observation correction:
preserve the untouched default and already observed automatic title synthesis,
stop the long speech through an ordinary owned key gesture, then request the
current focus through NVDA+Tab. Keep the same HWND/PID, released modifier edges,
fresh sequence boundary, actual eSpeak predicate and original total 20-second
budget. Do not move focus, synthesize test speech, accept generated-only output
or increase the timeout. All later exact history, opening and cleanup assertions
remain required.

This failure does not invalidate the independently successful corrected source
gate 48336550736 (nine complete modules/161 cases on each OS), and that source
gate does not turn the native result into PASS. The earlier a665 status-focus
failures, corrected source receipts and current 39c completion failure remain
separate historical observations. The optional source-union successor and
future retained-result/policy integrations retain their own identities.
