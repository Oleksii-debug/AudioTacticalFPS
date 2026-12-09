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
