# Original NVDA render observation: fixed read-only collector

This candidate collects the existing failed run [47189461469](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47189461469), job 144550578382, at exact source `4a58ab651fa4231cac755df37c0d716364789f51`. It does not repeat driver preparation, NVDA, capture, or application work.

The original primary log records 190 source checks passing. Native eCapture initialization then refused with HRESULT 0x80070005. The explicit render follow-up finished with ZERO_SAMPLES and a strict capture failure. Its matching queued row contains a FocusLossCancellableSpeechCommand and the focused edit control's value. That is a queued focus-style announcement; it does not establish that the requested gesture caused the utterance, or that any audible output reached the capture stream. The original failure and cleanup failure remain unchanged.

## Exact bytes to recover

The collector authenticates original artifact 15766782387 by its complete 1,491,603-byte size and SHA-256 `5cba838e0f7e11013590eafe6c476c02b7ba8990b3946a6a23446b18cf49f39b`, verifies every ZIP member's CRC, and retains the whole original ZIP. It independently binds the 1,825,024-byte report and the exact 510-byte before/597-byte after profiles to their already observed hashes. Every selected original member is retained without normalization.

Complete profile snapshots, the bounded complete nvda.log, the complete speech transcript, cleanup text, outcomes, and the actual removal command/request/process/stdout/stderr are emitted as reversible base64 frames. Each frame records the original total byte count/hash and exact offset. The full original report is retained; entire native audio_observations rows are printed without filtering endpoint/session state, mute, volume or peak fields. Literal property-key indexing gives a second diagnostic view while the raw property ordering remains in the original report.

## Admission and limits

The run, attempt-specific job, source, branch, workflow, artifact, original failed outcomes and collector source are independently observed before and after collection. The token goes only to api.github.com; signed archive redirects receive no token. The complete archive is bounded to 512 entries and 32 MiB expanded; hostile names, aliases, special files, encryption and unauthenticated bytes refuse. Selected members have fixed finite bounds. No retrieved content is executed.

Ten standalone stdlib contracts cover actual ZIP authentication/CRC and hostile paths, source-run/attempt metadata, complete-byte frames, typed/keyed property differences, original profile/zero-signal/focus-queue/removal bindings, and first-error preservation at byte writes. Their new execution and parsing are NOT_RUN while the local executor is unavailable. The proposed Ubuntu job requires all ten before its read-only API step and retains the original evidence and test output.

The new branch is `verification/res02-nvda-render-originals-20261203`. All 64 inherited workflow blobs were inventoried: 51 are byte-identical to the prior full review and 13 exact event headers were read again. None receives the new branch; no inherited create/workflow_run receiver exists and no PR or dispatch is created. Only the new bounded collector receives the push. The audit records exact source hashes and the original failure provenance. Root must refresh the branch/PR checks before publication.
