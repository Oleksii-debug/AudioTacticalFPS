# Canonical abstention decoding — scoped source acceptance

## Accepted change

Source donor `c840f76beaaa95a290c632bd0f876661af0930f4`, parent
`0aabd47d669eb08b510648dc3fe7056c9815f007`, changes only the research prompt/schema
and additive contracts in `tests/research/test_local_answers.py`.

The old constrained decoder allowed an abstention with every assessed part marked
`sufficient=true`; the independent application parser correctly rejected that
contradiction. The corrected decoder retains a nonempty list of genuinely missing
requested parts for an abstention, with `sufficient=false`. Its prompt explicitly
requires checking every requested part against every selected excerpt first. It
forbids relabelling a supported part insufficient. Answers still retain and cover
all requested parts. A supported negative answer remains an answer.

The parser, historical mixed true/false assessment acceptance, saved-note format,
source authentication, approval fingerprint mechanism and one-call local authority
are unchanged. The schema remains reference-free within the original 64 KiB cap.
No source/quality threshold, corpus, label, model, weight, timeout or output budget
was changed. This fix does not implement the separately owned multi-source relation
representation or duplicate-span-set parser correction.

## Actual evidence

| Scope | Recorded result |
| --- | --- |
| Original 22 complete source modules | 723 PASS, 0 FAIL, 0 SKIP |
| Focused service/provider modules | 174 PASS; included in the 723, never added |
| Unchanged product parser boolean cases | 2,040 PASS |
| Independent JSON Schema and actual b6000 native grammar | All 4,080 decisions agree |
| Baseline all-true abstention witnesses | 16 native-grammar admissions reproduced; all 16 rejected by the corrected grammar |
| Model inference or weights loaded | None |

The full source gate ran against the baseline worktree with the exact two-file fix
before it was committed. `source-qualification.json` binds those bytes to the later
source donor, records the execution base and lists every strict module result.
The native proof separately verifies exact AST equality of eight protected
functions. The baseline regression initially produced five source failures; its
raw console log was not retained, so it is not presented as an original artifact.
The retained exhaustive native proof independently reproduces the underlying bug.

`native-proof-original.json` is the first native receipt, unchanged. The portable
scripts were subsequently executed again as `native-proof-reproduced.json`; its
case decisions and schema identities match the original. This is a deterministic
proof repetition to verify the published reproduction instructions, not new model
or product-quality evidence. Executable fingerprints are recorded for each build;
byte-identical executables are not claimed. The upstream source hashes, grammar
byte counts and every native decision-output hash match between the two runs.
The native program uses the real C++ schema converter,
grammar parser and character matcher from clean official llama.cpp b6000 commit
`4762ad7316dcdec20016ab5985fb46a27902204d`. It loads neither a vocabulary nor weights.

The full source wrapper verified per-module JUnit and removed its temporary JUnit
files. Its complete test log and strict per-module JUnit summaries are retained in
`full-source-public.log`. The separate focused JUnit is
`focused-source-public.xml`. Public copies remove only ephemeral host/path values;
`public-copy-manifest.json` records original/public hashes and exact redaction scope.
Test identities, counts, timings, outcomes and ordering are preserved.

## Reproduce without a model

Use the source donor (or this evidence-only descendant) and a clean checkout of
official llama.cpp at the exact b6000 commit above. The baseline parent must be
available to `git show`. Keep compiler outputs outside the upstream checkout.
Python 3.12, GCC/G++, the existing source-test dependencies and `jsonschema` are
required. `python-dependencies.json` records the versions actually used. Do not
install or build the application; it is imported directly from `carr-library/src`.

From the repository root, using an already prepared source-test Python environment:

```bash
RESONANCE_REPO="$(pwd)"
RESONANCE_PROOF_DIR="$RESONANCE_REPO/carr-library/docs/evidence/res11-abstention-schema-20261209"
RESONANCE_LLAMA_SOURCE="/path/to/clean/llama-b6000"
RESONANCE_PROOF_OUTPUT="/path/to/separate/proof-output"

python -B "$RESONANCE_PROOF_DIR/build_native_probe.py" \
  --upstream "$RESONANCE_LLAMA_SOURCE" \
  --output-directory "$RESONANCE_PROOF_OUTPUT"

python -B "$RESONANCE_PROOF_DIR/prove_schema.py" \
  --repository "$RESONANCE_REPO" \
  --upstream "$RESONANCE_LLAMA_SOURCE" \
  --native-helper "$RESONANCE_PROOF_OUTPUT/native-grammar-probe" \
  --report "$RESONANCE_PROOF_OUTPUT/reproduced.json"
```

The scripts perform no downloads or model calls. The build script refuses changed
or mismatched upstream source. The proof refuses changed protected parser/service
functions; a later independently accepted parser change therefore requires an
explicitly reviewed new compatibility proof, not suppression of that guard.

The original complete source command, run from `carr-library/`, was:

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 python -B scripts/ci_check.py --jobs 2 \
  tests/e2e/test_provider_research_schema.py tests/e2e/test_provider_capabilities.py \
  tests/research/test_local_answers.py tests/research/test_local_answer_qualification.py \
  tests/research/test_research_answer_campaign.py tests/reader/test_referenced_span_snapshot.py \
  tests/reader/test_span_snapshot.py tests/reader/test_saved_span_compatibility.py \
  tests/reader/test_saved_evidence.py tests/research/test_saved_evidence_read_bounds.py \
  tests/citations/test_res11_span_preflight.py tests/storage/test_library_backup.py \
  tests/storage/test_library_backup_reading_state.py tests/catalog/test_quality.py \
  tests/catalog/test_insights_budget.py tests/catalog/test_res11_catalog_report_boundaries.py \
  tests/research/test_outline_export.py tests/research/test_review_matrix.py \
  tests/ui/test_academic_tools.py tests/ui/test_res13_academic_locale.py \
  tests/ui/test_res13_main_menu_caption_coverage.py tests/ui/test_desktop_handlers.py
```

## Existing workflow and next execution

The current [#3668 workflow at the immutable baseline](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/0aabd47d669eb08b510648dc3fe7056c9815f007/.github/workflows/res11-local-research-answers.yml)
triggers on pushes to `res11/plan6-research-answer-20261209`. Its existing
`campaign-v7.json` pins the old service/test blobs and all four old prompt hashes.
It also declares v7 `UNTOUCHED`; that cohort has now been executed and exposed.
Pushing the donor unchanged to that active branch would start an obsolete campaign
whose input preflight must refuse the changed source. Do not remove that refusal.

A material grammar change can justify one new regression-only execution of the
unchanged 70 exposed cases. It requires a distinct campaign identity, an exact new
source freeze and four prompt hashes, explicit regression status for **all** v1–v7
cohorts, the original policy and labels, original runtime/weight/budget/isolation
pins, exact first-output capture and no automatic retry. Keep the failed original
run [48391975356](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48391975356)
and all its source identities intact. Such a run could establish regression
behavior on the new source; it cannot provide untouched quality acceptance.

The existing campaign parser hard-codes six regression cohorts plus one untouched
seventh cohort. A regression-only continuation needs a separately reviewed explicit
campaign mode/version or an equivalent retained qualifier route; do not silently
change historical v7 roles, suppress source/provenance checks or edit the old
manifest in place. The preferred quality continuation is the current owner's one
composed candidate, including all accepted source fixes, followed by newly authored
and independently labelled v8 after the public source freeze. Preserve the old
seven cohorts as regressions, the independent semantic reviewer, source/restoration
checks and all original acceptance thresholds.

This evidence is **scoped source acceptance only**. All recorded semantic failures,
retrieval false positives, actual-model quality, Windows/NVDA requirements and
whole Plan 6 acceptance remain open. No model workflow, application build, final
installation or remote branch change was initiated by this donor.
