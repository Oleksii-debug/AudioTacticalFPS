# First 68 research qualification: original failure and technical bindings

The sole designated run on 68fa7bfe2dccc349f7dd716a4804c95317f804a2 is **FAIL**.
Its unchanged 1620-second shared budget ended after 35 first request attempts.
There are 34 original complete response envelopes and drafts; the next request
was canceled before a response was retained, and the final five cases did not
dispatch. All 40 prepared case rows remain present. No retry or replacement
response belongs to this package.

The original automatic cohort counts are v1 10/10, v2 10/10, v3 9/10 and v4 1/10.
The derived total is 30/40. The aggregate itself does not contain that total:
its audit encountered the missing v4 case06 request and preserved a FAIL error.
No primary JSON is repaired here. Content/status failures exist among completed
responses as well as the runtime coverage failure. The separate independent semantic
reviewer, using criteria frozen before seeing these outputs, accepts 30 cases,
retains 4 failures, and assigns no semantic verdict to the 6 missing outputs. The
failures are three missing-evidence abstention errors and one incorrect edition
range. Its complete original receipt and caption-counting-scope addendum are
copied unchanged. The addendum retains the caption verdict and does not change
the overall FAIL. Technical reviews are by the prompt implementer; semantic
adjudication is by the separately identified reviewer.

The byte verifier checks all retained source-only requests, per-mode/language
prompt prefixes, request fingerprints, generation envelopes, strict parsed
drafts, and authentically rendered quotations/citations. All 34 retained
envelopes parse successfully. Private synthetic notes are absent from every
request. All 54 source assets match their frozen text in the original library,
backup and restored library: 162 byte comparisons. The executed primary harness
reports 34 ordinary saved/reopened drafts and four backup/restore row-equality
checks. SQLite files were excluded by the upload glob; no additional local
database reopen is claimed by this review.

The server log contains 35 POST entries with HTTP200, including the explicitly
canceled task 2451. An HTTP log line is not a completed-generation proof. The
final technical receipt distinguishes 34 retained envelopes from 35 dispatches.
The initial local inspector's overbroad completed-HTTP field label was corrected
before publication; the review-material rows and every primary byte are unchanged.

Pinned runtime/model inputs remain unchanged. Actual server parameters are
temperature 0, seed 42, two CPU threads, 4096 context and a 512-token generation cap.
Observed median generation speed is approximately 3.40 tokens/second; the CPU
backend is icelake. These are measurements, not a causal hardware explanation or
a recommendation to tune sampling. No runtime, timeout, model or source change
and no model invocation is made by this technical review. Exact source gates
also completed 19 modules with 463 PASS and zero failures/skips.

The same commit's native artifact passes both EN/UK registered research journeys
with 113 checks per locale, actual Win32 simulated keys, observed native menus
and revalidated UIA/MSAA providers. Model transport is SYNTHETIC_NO_NETWORK.
Physical keyboard, spoken NVDA and actual model quality are not established by
that native probe.

## Restore and inspect without inference

`manifest.json` binds each original GitHub ZIP and every member by SHA256/size.
The Base64 files preserve the original ZIP bytes without recompression. Decode
to a new absent directory:

```bash
python restore_primary.py --output /tmp/research-68-primary
```

Use the existing source dependencies and an exact checkout of commit 68fa7bfe:

```bash
python -B inspect_first_outputs.py --source /path/to/checkout-68fa7bfe --artifact /tmp/research-68-primary/actual-qwen-first-68 --output /tmp/research-68-reinspection
python -B inspect_native.py --source /path/to/checkout-68fa7bfe --artifact /tmp/research-68-primary/native-first-68 --archive /tmp/research-68-primary/native-first-68.zip --output /tmp/research-68-native-review.json
```

These commands read retained evidence and source objects only. They neither
launch the application nor invoke a model. Replaying a structural verifier does
not adjudicate factual meaning. Earlier first215 failures remain separately
preserved and are not replaced by this later candidate.
