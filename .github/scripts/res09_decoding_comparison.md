# Predeclared MADLAD decoding comparison

This is an evidence collection experiment. A successful workflow means that both
declared variants completed and the reports were retained. It never changes the
production setting and never awards linguistic or whole-product acceptance.

## Fixed identity and one permitted variable

The product checkout is 8f1b3e10468d826575a47f0f221ad9b7c858109f,
repository tree 15fc2596fc9cd5064419f635eb5a0eacce594269.
The model is Nextcloud-AI/madlad400-3b-mt-ct2-int8 at
aa32bbdeba7880eff2096ec044cb155a340a9400. The five exact lengths and SHA-256
values are pinned in res09_decoding_compare.py and verified before inference
and after the experiment. The model is acquired once and reused locally.

Use CTranslate2 4.9.1, SentencePiece 0.2.3, CPU int8, four intra-op threads and
one inter-op thread. Run beam2 first, reap its model process, then run beam4.
No parallel model processes, sampling, changed target markers, length penalties,
token budgets, segment sizes, EOS policy, text rewriting or reference substitution.

The unchanged shared core requests beam_size=2. A diagnostic-only Translator
proxy verifies every original generation option, changes only beam_size for the
beam4 arm, and returns the native result without alteration. The installed
worker and production source files are not modified.

Primary API: https://opennmt.net/CTranslate2/python/ctranslate2.Translator.html
Model: https://huggingface.co/Nextcloud-AI/madlad400-3b-mt-ct2-int8/tree/aa32bbdeba7880eff2096ec044cb155a340a9400

## Inputs fixed before either inference arm

Run the exact existing res09_local_runtime_probe.py with --quality-review for
each arm. Keep every one of its 32 bilingual pairs, 64 directional quality
outputs, 80 wire requests, all original long-document cases, durable pause and
resume checks, literal/paragraph checks and 12 exported files. The harness
checks those counts. It also compares the complete ordered model-input token
hashes and all non-beam options across the two original product-probe runs.

Add eight existing bilingual UI pairs, translated in both directions (16
additional outputs per arm). Use the exact translation_labels.py and
search_labels.py blobs pinned by the harness. In dictionary order, take the
first four entries in each file whose English length is 40..180, Ukrainian
length 20..240, both end in a full stop, neither has leading/trailing whitespace,
and neither contains a brace, ampersand, percent sign or newline. Do not edit
either side. Record the selected text, source blob, ordering and SHA-256
identities in predeclaration.json BEFORE loading either model. Reject exact
overlap with the existing 32 pairs.

These controls have the application UI domain. They were not selected by model
output. Their presence in model pretraining is unknown, and they are not an
independent professional book-translation gold set. Existing references are
review aids, never exact-match acceptance targets or model inputs for the
opposite direction.

The auxiliary in-flight cancellation request uses a word-bounded prefix of the
existing public English long fixture, recorded before inference. It does not
replace or shorten any of the original 80 requests. After an actual native
inference start is observed, disconnect its HTTP client, require the unchanged
server's cancellation acknowledgement and fewer completed units than the full
request, then repeat the first already-observed UI input to verify recovery.
There are 80 original completed requests, 16 UI requests, one intentionally
cancelled request and one recovery request per complete arm.

## Evidence and failure handling

Keep separate raw server and product-probe stdout/stderr, every full product
export and quality review, raw UI responses, per-native-call parameter/input
hashes and timings, peak process RSS, startup timing, actual cancellation timing,
all subprocess exit codes and timeout flags. Preserve partial evidence on any
failure. No silent retry of translation, no fallback and no baseline overwrite.

Use the existing loopback-only kernel network namespace, with no external
routes and no effective capabilities during model execution. The original
600-second product quiet-response allowance remains unchanged. The separate
experiment ceiling is 60 minutes; each complete product probe has a 30-minute
process ceiling. A timeout, SIGKILL, missing server-exit receipt, source drift,
or incomplete arm cannot qualify a configuration.

## Comparison and decision, declared before results

Review all 64 original directional cases, all base and long-document exported
sections, and all 16 UI outputs side by side. Record target language, omissions,
meaning, names, numbers, negation, tense, terminology and fluency. The seven
previously identified material errors are a starting observation, not a selected
test subset or a target for hard-coded fixes. Both previously observed Russian
sections under a Ukrainian target remain disqualifying if present.

The beam4 setting may be proposed for production only if ALL of these hold:

1. Both complete unchanged application runs pass their existing contracts and
   EOS/literal/paragraph checks; all original source and token identities agree.
2. Full bilingual review finds zero wrong-target-language output and no new
   material regression anywhere, including the UI control set.
3. Material error count is strictly lower than the newly measured beam2
   baseline. An unchanged result or a style preference is not an improvement.
4. Peak beam4 model-process RSS, including startup, fits the existing 4 GiB
   managed runtime reservation. Startup stays within its existing 180 seconds.
   Original request deadlines stay within 600 seconds.
5. Beam4 elapsed time for the complete original 80-request probe is at most
   three times the baseline in this same sequential experiment. Cancellation
   reaches the unchanged next-unit boundary and recovery succeeds; its measured
   stop latency is at most max(10 seconds, three times the baseline), and always
   below the unchanged 600-second limit.

Resource measurements and these eligibility conditions must be reported even
when they fail. The helper only records them; it does not promote settings.
Any remaining material linguistic error keeps professional quality FAILED.
Even satisfying this comparison is not independent professional book quality,
installed Windows qualification, distribution clearance or whole-product DONE.

If beam4 fails any criterion, retain beam2 and preserve the failed comparison.
Do not add another decoding arm, change inputs, weaken expectations or silently
rerun under different parameters after seeing results. A further experiment
requires a new explicit predeclaration and review.
