# RES-09: bounded MADLAD CPU acceptance and independent quality review

## Verdict

**Native Linux application path: PASS. Linguistic qualification: FAIL in both directions.**
The bounded native segmentation corrects the actual long-request completion
blocker. This candidate model must not be described as a quality-qualified
English/Ukrainian product runtime.

This record preserves the complete frozen corpus and distinguishes executed
technical checks from the subsequent independent bilingual review. The original
probe's quality sheets remain unchanged; their automatic semantic-review fields
are NOT_RUN. The independent findings below are an additional review, not an
exact-reference score or human/NVDA sign-off.

## Exact source and evidence

- Diagnostic source: 57809997d6964abfb17e3533d763a3e0234a80a2.
- Separately checked-out product: f438b4cf279bf51559f62277db8a34255e5c9d15.
- Workflow run: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47004797780
- Executed job: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47004797780/job/143906887329
- Artifact: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47004797780/artifacts/15674581795
- Artifact ID 15674581795; 342007 bytes; SHA-256
  e96cd8e9260b801beaeb10fbf789add18d34b0eea9f31bcf0b0739c0f2b6817d.
- The archive was actually downloaded, independently hashed, bounded, and read.
  It contains 36 evidence files. Both commit files match the source identities
  above. All twelve exported-file hashes and both quality-sheet hashes match
  runtime-evidence.json.

Important member hashes:

| File | SHA-256 |
| --- | --- |
| server.log | f51d094f9819e89404c7c4f4d626a7e5ebcd525767fe256e13370dcaa7460f8c |
| probe/runtime-evidence.json | 5fb026e7daef01def08004ebebdb4b79434e98a2d3296fc46e70b49f8d64037b |
| probe/quality-review-en-uk.json | 4009531ca7e1b756c623291869f0e7fa2fc1ad6d8bfa6773afa498cff7bb424f |
| probe/quality-review-uk-en.json | 984987557add2f589c4aeecf80f2e876f671b0bec912218109e6a84773e54c29 |

## Executed component checks

The actual Ubuntu CI job reports **45 passed in 0.62 seconds**, with no failures
or skips. The exact helper blob is cb3c28b214602639675c7b91c807a71039cea391;
the test blob is e92c2f242667a55ba78dd450e557b4af85fc5b79.

A separate clean detached checkout of the same diagnostic source also executed
all 45 cases locally: 45 PASS, 0 FAIL, 0 SKIP in 0.61 seconds on Linux,
Python 3.12.16 and pytest 9.0.2. This was a component run without model inference.
Its log SHA-256 is
03409508ef1c9582ea9c48d13ed4f761fc01face4c41af32269af2ff466db66e.
The local component result is separate from the actual CI Python 3.11/native run.

## Actual native execution

The workflow uses CTranslate2 4.9.1, SentencePiece 0.2.3, CPU int8,
intra_threads=4, inter_threads=1 and beam_size=2. The public model is
Nextcloud-AI/madlad400-3b-mt-ct2-int8 at
aa32bbdeba7880eff2096ec044cb155a340a9400.

Before/after file manifests are byte-identical. The principal input hashes are:

- model.bin: 77b9fd9ab97c1259d07089b5f854393dad81bc5fb5647d3f9a5d101c94f40daa.
- spiece.model: ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c.

The source retains the whole-request 4096-token admission, 4500-character HTTP
limit, 600-second client limit, and the original full probe. It validates every
source span before native work, with at most 400 characters and 128 input tokens
per span. Every accepted native result must reach EOS below its decoding cap;
a later failure cannot produce a partial successful HTTP response.

Actual telemetry contains 82 completed inference calls, including two direct
startup smokes, and 120 completed native segments. There are exactly 80
application POSTs: 40 per direction. No inference call remained incomplete.
All observed native spans satisfy the source/token bounds, and their output
counts are below their recorded decoding limits.

| Direction | Source characters | Whole input tokens | Native spans | Output tokens | Native request seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| en → uk | 4498 | 1063 | 13 | 1584 | 181.850 |
| en → uk | 2642 | 625 | 8 | 925 | 105.755 |
| uk → en | 4497 | 1505 | 14 | 1138 | 128.219 |
| uk → en | 2163 | 723 | 7 | 542 | 61.019 |

The former 4498-character control completes in 181.850 seconds. Its largest
native span has 96 input tokens; its slowest span takes 15.435 seconds.
The previous 600-second-budget run 46994995625/job143871872988 had completed
38 POSTs, then recorded the start of this long control without a completion
before the client reported gateway uncertainty. That older evidence did not
capture sufficient process telemetry to distinguish all native failure causes;
no unobserved cause is asserted here.

The full en→uk application direction takes 375.428 seconds; uk→en takes
258.815 seconds. Both produce APPLICATION_PATH_PASS. The probe checks retained
source bytes and anchors, explicit directions and zero-budget authorization,
pause after one durable receipt, reopen/resume, unchanged accepted prefix,
three rejection controls, completed-job idempotence, exact ordered requests,
HTTP response/receipt bindings, all six export representations per direction,
literal sections and source/derivative separation.

Inference runs after acquisition in a distinct Linux network namespace with
loopback alone, no IPv4/IPv6 default route, zero effective capabilities and a
clean environment. The actual log records namespace net:[4026532314] versus
host net:[4026531833]. These are the workflow's inference isolation controls;
the generic application probe alone does not attest a remote server or weights.

Cleanup records client_exit_status=0 and alive_before_cleanup=true.
The server was still present with 314 percent CPU accounting and 3173740 KiB
RSS before the normal cleanup; server_wait_status=143 follows its deliberate
termination. This is not a recorded OOM or unexpected server death.

## Independent English → Ukrainian review

All 32 quality cases and the initial note and complete long document were read.
The decisive failures include:

| Evidence | Observed issue |
| --- | --- |
| Q023 | Exact neutral identifier QX-17 becomes QX- 17. The emitted exact_tokens flag is false. |
| Q032 | The first paragraph is Russian: “Сначала проверь источник.” The requested target is Ukrainian. |
| Initial quoted note | Output is Russian, gains unbalanced quotation, and invents a causal connection: the term resonance supposedly means that the door was not locked. The source has separate statements. |
| Q002 | “Not locked” becomes “не були зачинені”, changing an unlocked door to a door that was not closed. |
| Q004 | A past event becomes present tense; the derivative also uses the Russian-influenced “ломається”. |
| Q027 | Past reading becomes present reading (“читає”). |

Additional fluency or terminology issues are distinct from these failures:
an internal space in “п’ ять” (Q008), grammatical gender in Q020, spacing inside
quotation marks (Q022), and an ambiguous rendering of retaining one's copy
(Q012). Infinitive instructions in Q025/Q030 are not rejected merely for
differing from the reference wording.

The long source has 7140 characters and the derivative 7298. Both contain
60 occurrences of the quantity 17 and 120 sentence units. There is no
whole-unit omission or duplication. One statistical “sample” is nevertheless
rendered as “Збірка” instead of “Вибірка”; preserving unit counts does not
establish factual or terminological quality.

## Independent Ukrainian → English review

A second reviewer independently read all 32 cases and the whole long document.

- Q018 changes the scientific response, “відгук”, to “echo”.
- The initial note adds quotation marks around formerly unquoted narration:
  the term-resonance sentence becomes quoted speech.
- Q011 Mykola → Nicholas and Q012 Petro → Peter are identity-fidelity cautions
  involving anglicization, distinct from accepted transliteration variants.
  Olena/Elena and Kyiv/Kiev are not counted as errors by exact matching.

The long source has 6660 characters and the derivative 7170. Both retain
60 occurrences of 17 and 60 complete paired units (120 sentence units).
All 60 resonance mentions are retained. Exactly the first three of 60 Kyiv
mentions become “The location”; the other 57 become Kiev. The named entity is
therefore lost in three units despite complete structural coverage. Units
40, 59 and 60 also soften obligation from must to should.

The independent reviewer found the other central case checklists preserved;
minor wording differences were not inflated into additional hard failures.
The direction remains linguistically rejected because of the scientific and
entity-fidelity failures.

For the independently read reverse structured export:
SHA-256 fe4a9022dc42793502ac6f31f34bdfc03b87c85d9da1220b194bdd621a0a7c6c.
Its long source text hashes to
62b9f841680133c3770da1f050e954db5f2689de0d1f4d3159185e2db3d2d35a;
the long derivative hashes to
3bfa9c4f03d2bdd9f19b4e7e349bd388b45b5069820a2dc799d754dd73359e0a.

## Closure and next action

DONE: bounded-segmentation source review; exact 45-case component execution;
actual pinned Linux model execution; original long-request completion;
full synthetic application/receipt/export route; bounded artifact inspection;
independent review of all 64 cases and both long documents.

FAIL / open: linguistic qualification of this model/profile. Correct the
identifier-preservation path through the existing literal mechanism, and
investigate the existing model/provider route or an already qualified alternate.
Retain the original corpus, source/literal fidelity, explicit local authorization
and current request/decoding/deadline limits. Do not repair these findings by
editing the acceptance text, silently normalizing model claims, or raising the
transport timeout again.

The validated server is on the diagnostic branch. This run does not establish
installation of that worker in the final product. Product integration, current
head acceptance, native Windows, manual NVDA and distribution rights retain
their own evidence. No verdict is transferred from diagnostic578/productf438
to candidate4718 or later source.
