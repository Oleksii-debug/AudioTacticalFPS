# RES-07: score independently annotated observations

This optional developer tool calls the existing WER and timing/DER evaluators.
It is not a recognition or diarization engine, and does not change the supplied
worker protocol or runtime inventory. Dependencies: assembled #251 including
#215/#364 (exact WER and mixed-script words), #249 (timing/DER) and the
equivalent integrated changes of #461 (cancellation and known silence).
The bare handoff branch does not yet contain all these APIs.

On the assembled source, from carr-library:

    PYTHONPATH=src python scripts/qualification/res07/score_observation.py MEDIA REFERENCE.json HYPOTHESIS.json
    PYTHONPATH=src python -m pytest -q scripts/qualification/res07/test_score_observation.py

On PowerShell, set `$env:PYTHONPATH = 'src'` before the corresponding commands.
Save stdout only to a new local report path if desired. Reports contain private
words, labels and hashes; do not commit them. No network or model calls.

Both JSON files have exactly these fields:

    {
      "schema": "res07-observation-v1",
      "role": "reference",
      "origin": "independent_review",
      "media_sha256": "REPLACE_WITH_EXACT_MEDIA_SHA256",
      "duration_ms": 1000,
      "text": "Привіт world",
      "cues": [{"id":"a","start_ms":100,"end_ms":400}],
      "speakers": [{"speaker":"A","start_ms":100,"end_ms":400}]
    }

Use role hypothesis and origin observed_output for the actual observation.
For controls use synthetic_control on either side. Each field text, cues and
speakers must be provided on both sides or be null on both sides. Null means
not evaluated. Empty text means known silence (WER denominator undefined);
empty intervals mean an evaluated empty annotation. Cue IDs must be aligned
independently, not assigned by ordinal position. Speaker annotations must
describe actual speech activity with overlap, not fixture placement ranges.

Obtain the exact media SHA-256 using Get-FileHash on Windows or sha256sum on
Linux. Confirm duration independently from actual media playback/decoding.
The scorer binds the bytes it reads, but does not decode media, establish
annotation independence, validate a worker receipt or authenticate origin
claims. Before using a real hypothesis, run the product's existing verified
completion/export route, retain the receipt and model/runtime identity, and
derive the observation from those outputs without editing recognition errors.
Do not infer speakers from Whisper text alone: the supplied V4.3 does not
implement diarization. Retain the separately observed diarization output.

Report metrics are independent. The word error denominator, cue coverage,
boundary errors, missed/false-alarm/confused speaker-time and DER remain
separate. MEASURED is not a quality threshold or PASS. No model execution,
listening, native UI or accessibility is certified by this report.

## Evidence at source checkpoint

Linux isolated pytest: 19 passed. Exact timing module blob
00f5cdbff23d131ae3f94c684a8fbbb693cbfe37 and locally composed #461 quality
blob 1f95ab16d22973bbcd3f606f19d8d3bf75045b6b were used without stubbing the
metrics. The test corpus is synthetic, including a real PCM container with
deliberately artificial annotations to exercise the scoring contract.
WER 0.5, boundary mean 15 ms, DER 1/3 on the control do not describe the
acoustic quality of any model. Private worker, weights, full checkout,
production inference and Windows/NVDA remain NOT_RUN.


### Optional normalized character error rate (CER)

Pass `--cer` to the same observation scorer, or `include_cer=True` to
`score()`. The default report remains unchanged. This emits an additional
independent `metrics.cer` result for Ukrainian, English, mixed text and other
scripts; WER, timing, DER, provenance and acceptance fields remain separate.

The metric uses the existing normalized character units: letters and numbers
with attached combining marks, NFC, Ukrainian stress normalization, case
folding, and editorial punctuation/space omission. It is not raw code-point
CER and is not directly comparable to differently normalized benchmarks.
Both sides must fit the existing 2,000-character-unit limit. An exact empty
reference denotes known silence: CER is undefined (JSON null) and insertions
are counted. Null annotations mean NOT_RUN, not silence. No inference,
listening or acoustic qualification is implied.
