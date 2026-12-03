# Supplied JSON observation adapter (RES-07)

This qualification-only adapter consumes the existing supplied worker JSON shape
(duration in seconds, text, segments with start/end/text). The public bridge
checks this shape in `scripts/supplied_asr_v43_bridge.py` and verifies that the
selected JSON equals the private worker metadata. No replacement ASR is introduced.

Integration prerequisites: PRs #471, #485, #507 and the quality/timing APIs they
use. PR #251 is the shared integration candidate. The isolated work branch does
not contain all prerequisites.

1. Run the existing supplied adapter locally with JSON enabled and verify the
   completed job using the existing service. Select the JSON output for the
   exact input index; record the source and output SHA-256 from the accepted
   job/config/receipt, not hashes blindly computed from an unverified export.
2. Keep the original media, worker JSON, verified receipt and recorded hashes
   locally. Run:

       python scripts/qualification/res07/supplied_json_observation.py MEDIA OUTPUT_JSON --media-sha256 SOURCE_HASH --output-sha256 OUTPUT_HASH > hypothesis.json

3. For an ordinary PCM WAV, use the existing fixture text reference or an
   independently reviewed reference and run `score_pcm_observation.py`.
   For cue timing, provide `--cue-map MAP_JSON` with a list of explicitly
   aligned unique cue IDs in output segment order. Assign unmatched cues unique
   IDs not used in the reference. Never infer alignment from ordinal position.
   Omit cue evaluation on both sides when no independent alignment exists.

Rounding is decimal half-up to integer milliseconds. Empty, sub-millisecond
collapsed, out-of-bounds or out-of-order segments are rejected for qualification,
not clipped; the production bridge may accept some of these. Review separately.
Speaker fields are deliberately ignored: ASR segmentation is not diarization.
The adapter checks byte digests but does not independently authenticate the
receipt, prove the media-to-output relationship or verify the actual duration.
The caller supplies those identities; the PCM scorer verifies duration separately.
The output annotation schema does not retain the worker JSON hash; keep the
source artifacts and command record for audit. No private artifacts in GitHub.

Evidence: 28 new synthetic tests, 100 combined tests passing using both prior
composed modules and the current #251 quality/timing blobs (snapshot
a3e792312f42b459d6d4de6607762e707c5bea2e). These are component/contract tests, not
real inference, listening, native UI or NVDA acceptance. No final build.
