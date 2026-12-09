# Independent review of the first twenty actual 7ac outputs

**Overall independent result: FAIL — one summary procedure is not preserved.**

This package retains the first outputs from exact source
`7ac6ecfae8117b86adb05da9df8b6c996070bf21`, product tree
`e2910b8190efa1b7e015697c8dae7ce54545b7ff`, actual Qwen workflow
[48323526968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968).
The automatic gate passed all twenty cases. Independent review accepts nineteen:
the exposed original cohort has nine passes and one failure; the fresh v2 cohort
has ten passes. Both cohorts are now exposed. This evidence does not replace
earlier retained failures or qualify a later implementation.

Regression case `summary-uk-archive-record` changes the second required procedure.
The exact source says archive-sensor readings are compared with a control
instrument every 27 days. The generated claim is:

> Періодичність звернення показів архівного датчика - кожні 27 днів.

The interval and E2 attribution are correct, but the operation and its comparator
are not faithfully preserved. The unchanged acceptance policy requires both
procedures and their intervals. Correct numeric substrings and the separate
authentic quotation panel do not repair generated prose.

All twenty response schemas and requested languages pass. Eight abstentions are
correct. Nineteen of twenty generated claims are source-supported; there are no
wrong source mappings or changed original quotations. The complete independent
claim-by-claim reasoning is in `independent-claim-review.json`.

## Primary bytes and provenance

Four original downloaded GitHub artifact ZIPs are retained as Base64 text so
their original archive bytes and all 166 contained files remain reproducible:
actual Qwen, the separate synthetic native-entrypoint run, and the EN/UK failed
director-NVDA prerequisite runs. `manifest.json` binds every ZIP and every member
to SHA256 and byte size. The Base64 files are archive encodings, not model files.
No raw request, response, report, draft or log was edited.

The actual Qwen run used temperature 0, seed 42, CPU execution, two threads,
context 4096 and maximum prediction 512. The unchanged request wire has no
sampler overrides. `independent-review-context.json` records exact pinned
upstream handling and clearly separates observed flags from inferred defaults.
There is no evidence that random-temperature sampling caused the semantic error.
The optional typed JSON helper is not a remedy for this procedure error.

The earlier native-entrypoint evidence uses synthetic transport and event-driven
controls; it does not establish physical keyboard or NVDA operation. Director
NVDA run 48323537727 passed 439 source tests in each language, then stopped at
the required >=440 gate. The receiver-owned workflow selected an entire missing
director test module and other newer native contracts while checking out the
older PR head. `nvda-inventory-comparison.json` records the exact missing source
inventory. Actual NVDA was NOT_RUN. The later receiver/native reconciliation at
`96b46be836118bdfd498216556eb435a17346e4d` is separate work with separate evidence.

## Reproduce the retained evidence checks

Use the standard-library restoration helper to create a new evidence directory:

```bash
python restore_primary.py --output /tmp/research-7ac-primary
```

It verifies every encoded file, ZIP, CRC and member digest before extraction.
Then use a dependency-prepared Python interpreter with an exact uninstalled
checkout of the tested commit:

```bash
python review_actual_answers_7ac6ecfa.py \
  --source /path/to/exact-7ac6ecfa-repository \
  --evidence /tmp/research-7ac-primary
```

The reviewer reconstructs all twenty exact request fingerprints, strict parsed
responses, quotation/asset/edition mappings and rendered drafts without a model
or network call. Its semantic judgments are explicit results of independent
reading, not an automatic entailment classifier. It writes the same retained
`independent-claim-review.json` with SHA256
`e8b1a75cc17d69562ab6c9797268c99c547f34ff25011e17f49b4b4adb3895a4`.

The portable reproducer changes only the original scratch-path configuration to
explicit arguments. Review and original-artifact hashes are preserved. A future
generic prompt or implementation correction must retain these failures and use
a fresh independently authored untouched cohort under the unchanged policy.
No new inference, build, application installation or whole-plan DONE is claimed.
