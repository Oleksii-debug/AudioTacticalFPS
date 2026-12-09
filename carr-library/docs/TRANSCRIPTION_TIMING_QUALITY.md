# Local transcription quality: time boundaries and speaker attribution

This independent, standard-library-only scoring module complements
`transcription_quality.py` (word comparison and the WER candidate in #215).
It does not run an ASR or diarization model, infer speaker identity, alter a
worker receipt or change the supplied Whisper protocol. #238 remains the
separate worker/output byte-binding candidate.

Use `review_cue_timing(reference, hypothesis, duration_ms=...)` from
`carr_library.transcription_timing`. Each row must contain exactly
`id`, `start_ms`, `end_ms`; IDs are independently aligned by the reviewer,
not assumed to match by ordinal position. The report separates missing and
extra cues from signed start/end errors and mean/max absolute boundary error.
No matched cues means the numeric errors are undefined, not zero.

Use `review_speaker_timing(reference, hypothesis, duration_ms=...)` with
rows containing exactly `speaker`, `start_ms`, `end_ms`. All intervals
are half-open integer milliseconds. Annotate the whole recording, including
silence, and provide reference/hypothesis independently. The report uses
exact global one-to-one anonymous label mapping by maximum overlapping
speaker-time. It reports missed speech, false alarms and confusion separately,
with overlap included and a zero collar. Repeated intervals of the same
speaker count once; simultaneous different speakers each contribute time.
DER is total erroneous speaker-time / reference speaker-time (undefined
without reference speech, potentially above 100%). This is an explicit
evaluation profile, not interchangeable with a collar-based or overlap-excluded
metric. A changing label is penalized by the global mapping, not treated as
a new correct speaker on each interval.

Both APIs have explicit bounded input, recording-duration and cancellation
contracts. Speaker assignment is limited to 12 labels per annotation;
up to 100,000 rows per annotation and recordings of up to seven days are
admitted. No external service or dependency is needed.

## Exact evidence, 2026-11-30

Base `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`. Exact source blob
`00f5cdbff23d131ae3f94c684a8fbbb693cbfe37`, test blob
`cb3ccff7e2166f3dd6dff3b53cba511d49ff0492`.

From the product directory:

    PYTHONPATH=src python -m pytest -q tests/test_transcription_timing.py

Isolated exact-blob run: 19 passed in 0.12 s, including an independent
per-millisecond exhaustive label assignment oracle for 100 seeded
synthetic cases. Example: 200 ms reference speaker-time, 20 ms missed,
30 ms false alarm, 20 ms confused gives DER 35%. Two speakers overlapping
50 ms, with one omitted by the hypothesis, yields DER 50/150 (33.33%).

An additional local probe evaluated 10,000 reference and 10,000 hypothesis
intervals spanning 10,000 seconds; each hypothesis lost 20 ms relative to
its 900 ms reference. It returned 200,000 ms missed of 9,000,000 ms
reference speaker-time (DER 2.2222%), 0 false alarm, 0 confusion, in
approximately 0.108 seconds on this test host. This measures the scorer,
not long-recording transcription.

Full repository pytest, actual model inference and weight hashes, native
offline isolation, word accuracy of real speech, automatic cue alignment,
diarization output adapter, actual speaker quality and Windows/NVDA:
NOT_RUN. An input annotation for the scorer must not be presented as an
actual model hypothesis. No release or installation has been performed.
