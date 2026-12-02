# RES-09: actual local application-path acceptance

Run the following only against an explicitly selected, already running
LibreTranslate instance on numeric IPv4 loopback, with both reviewed model
directions available. The probe never installs models, launches a server,
reads an existing library, reads a real credential, or sends private text.
It creates synthetic retained documents in a disposable LibraryApp library, and uses the production TranslationService, ProfileStore,
BudgetLedger, ProviderGateway and DirectTransport, with a transparent request
counter. It creates a new output directory; do not reuse an old evidence folder.

From carr-library, with the reviewed source dependencies already available:

~~~powershell
$env:PYTHONPATH = "src"
python -m pytest -q tests/assistant/test_res09_runtime_probe.py tests/assistant/test_res09_runtime_probe_wire.py
python scripts/res09_local_runtime_probe.py --origin http://127.0.0.1:5000 --model-label operator-reviewed-local-models --output "$env:TEMP/res09-runtime-new" --allow-loopback
~~~

Adjust the port to the already running server and choose a new output folder.
For Linux use PYTHONPATH=src before the commands. The model label is an
operator label, not a loaded-weight attestation.

The probe uses two synthetic documents in each direction, including names,
numbers, polysemy, headings, quotations, literal code and a long repeated
paragraph. It measures the exact imported module bytes; checks no traffic
during preview/submission, pauses after one durable provider receipt, reopens
the same job, compares the full accepted prefix and the exact ordered text
request hashes, and checks the ledger, budget, completed-job idempotence,
original asset bytes and edition/asset/workspace anchors, distinct derivative bytes,
structured document lineage and literal sections, and all six export-file hashes.
It tests rejection of an absent direction, a changed profile model label and
a deliberately changed cached inventory inside its disposable library.
Those last two are negative controls, not evidence that real model weights
were changed or that a live server inventory was refreshed. It restores the
profile and cache before resuming the job.

Only a successful run produces runtime-evidence.json. APPLICATION_PATH_PASS
means the application path against the selected endpoint passed; a synthetic
or echo server could satisfy the protocol without any neural inference.
Model identity, model inference, server network isolation, linguistic quality,
rights and NVDA remain independently open. A failed or interrupted probe
may leave partial exports but no completed evidence marker. Delete only the
disposable output after review, never a user library.

## Independent qualification before closing V3-V

- Run the RES-09 Argos archive evidence utility from #452 and #454 on the two
  actual archives, compare trusted pins if available, and review the exact
  package licenses/notices and dependency obligations. A measured hash alone
  does not establish a trusted origin.
- Verify the exact installed/loaded model files, engine version and native
  egress isolation separately. Do not equate the profile label or /languages
  response with loaded model identity. Record actual inference for each direct
  direction separately, including the endpoint and measured source versions.
- Have a bilingual reviewer inspect the generated original/translated and
  structured bilingual files: names (Olena/Олена and Kyiv/Київ), quantities
  42 and 17, both meanings of bank and замок, quotation boundaries and negation,
  consistent resonance/резонанс terminology, and omissions/duplication across
  the long paragraph. Record errors, examples and reviewer decision, not an
  inferred quality score. Literal fenced code must be unchanged. Native
  keyboard workflow and actual NVDA speech remain separate acceptance checks.

## Cloud evidence for this addition

Base: 72e6a5c066e3ed791d8d97134aefd65510379d12. Linux Python 3.13.5;
63 component checks passed, including 61 helper tests and two real loopback
TCP/Gateway/SQLite tests using synthetic HTTP responses and extracted
source classes (not a full checkout). DirectTransport, ProviderGateway and
BudgetLedger fragment fingerprints match the base. Source syntax check passed.
Actual full application path, actual model archives, real inference,
linguistic quality and Windows/NVDA: NOT_RUN. No final build or install.


## 2026-12-02 — reconciled quality and model evidence candidate

Source checkpoint: `531d105817d5b2201d1106186d449455f3e714e3`; handoff base `ebae42e8af6c9396f32e48bf8732b662bfe62b8e`.
[PR #934](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/934) reuses the
exact model/quality evidence stack from #631 (head
`a7abc6823eb886ab02866376ee533e318d815d17`, including #491/#514 observer
and export checks). It also composes only the `blocks()` changes of #789 and
#237 while retaining the other structure and receipt validation functions.
This does not introduce another translation engine.

After approved archives, installed trees, engine and network isolation have
been independently reviewed, use the same local probe with the optional
frozen 32-case bilingual corpus (64 directional cases):

~~~powershell
$env:PYTHONPATH = "src"
python scripts/res09_local_runtime_probe.py --origin http://127.0.0.1:5000 --model-label operator-reviewed-local-models --output "$env:TEMP/res09-quality-new" --allow-loopback --quality-review
~~~

Both quality-review JSON files bind exact originals, derivatives and
reference/checklist records. The references are not sent as inputs.
Their diagnostic fields do not certify meaning or fluency. Review each
direction and report failures separately. A preserved literal token does not
make its surrounding prose correct. Newly captured Markdown paragraphs
protect matched inline code and narrow standalone uppercase
underscore-number forms such as A_B-09, without re-parsing stored jobs.
QX-17 and arbitrary names, terminology, headings containing code and plain
text identifiers are not automatically protected by this narrow profile.
Splitting prose can also affect linguistic quality; verify context.

The separate [model candidate record](RES09_ARGOS_MODEL_CANDIDATES_20261130.md)
contains the historical archive and installed-tree pins and rights boundary.
Historical real inference [run 46694756914](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46694756914)
showed critical semantic errors in both directions. The 2026-12-02 review
on #934 records 3 of 4 exact identifier failures; linguistic acceptance
remains FAIL for those historical model outputs, not a result of this
new source checkpoint. No new model execution or distribution approval.

Independent current-run source checks (Linux/Python 3.13.5):
- Two exact donor pytest modules, with Git blob hashes checked against the
  published files: `python -m pytest -q tests/assistant/test_res09_quality_cases.py tests/assistant/test_res09_quality_literal_slices.py`
  in an isolated copy: **261 passed in 0.29s**, exit 0. Synthetic fixtures;
  no inference or full application.
- Exact extracted `blocks()` fragments (original 3020 characters/FNV-1a
  b01390c8; composed 4104/2f61ddc1), exact literal helper Git blob
  b5617f2a31660dd71e5de519e80754893057a593, controlled input validator:
  93 isolated cases, baseline 71 FAIL / 22 PASS, composed 93 PASS.
  Covers false fence boundaries, line-start inline code, narrow IDs,
  non-matches, indented/empty headings, source offset geometry and
  cancellation. Donor full-application tests are included, but NOT_RUN.
- Tree audit: 30 product paths differ from the fresh handoff base; all six
  intervening independent handoff paths preserved. 1766 non-tree entries
  checked by exact path/type/mode/blob. No final application build or paid
  provider call. Full exact-head pytest, new real model inference, loaded
  weight identity, model rights, native Windows keyboard and NVDA NOT_RUN
  in this execution (direct Git DNS unavailable; no engine/model files).
