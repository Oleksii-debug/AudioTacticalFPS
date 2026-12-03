# Explicit HPLT EN↔UK CPU qualification

## Decision and current boundary

This candidate adds a source-only qualification path for the two official HPLT v2.0 + OPUS translation models. It does not change an installed runtime, a saved connection, a default, the Qwen/MADLAD choices, or the existing Q001–Q032 bilingual corpus. Conversion, inference, resource measurements and linguistic acceptance are **NOT_RUN** until the actual fixed source is executed. A successful controller result means the owned runtime and application path completed; language quality remains **NOT_REVIEWED**.

The actual Linux Qwen64 run 47060104286 completed its application path but the independently reviewed outputs contain 15 material failures across 64 directions. That evidence is retained separately at commit fae89b2bf722b1456726c88c7bc08d46b968f9df. A new prompt would be a hypothesis: the existing Qwen prompt already asks for faithful translation, Ukrainian rather than Russian, preserved numbers/identifiers and no additions/omissions. This candidate tests a dedicated bilingual model without embedding any of those observed answers or changing the acceptance corpus.

## Fixed public model and runtime plan

The publisher explicitly supplies both directions under CC-BY-4.0. Each original numeric checkpoint is 307,935,566 bytes; together 615,871,132 bytes. These are disk sizes, not a measured resident-memory or speed claim.

| Direction | Official publisher revision | NPZ SHA256 |
|---|---|---|
| EN→UK | [HPLT/translate-en-uk-v2.0-hplt_opus,96dd95196d381304e0127be1917f7180c565ed4c](https://huggingface.co/HPLT/translate-en-uk-v2.0-hplt_opus/tree/96dd95196d381304e0127be1917f7180c565ed4c) |175586ed42c3f52ab8a62d2c334ead615cde02ab3332c544fdb32a651f5f3c08|
| UK→EN | [HPLT/translate-uk-en-v2.0-hplt_opus,d99972f6c264208bad811c8e836557cc0e511362](https://huggingface.co/HPLT/translate-uk-en-v2.0-hplt_opus/tree/d99972f6c264208bad811c8e836557cc0e511362) |da505c6a4d31db8f73598962f4cb9942f8b55657811912c70523b028e1f5c28b|

Both published tokenizers have the same 1,642,012-byte content SHA256 a57065267cdc1d75d64780a5286cd4d1279b4a037bab11540f61ed3989155238. The lock records both immutable publisher URLs. One verified copy is reused; no community conversion, remote Python code or arbitrary operator model is admitted. Keep the publisher attribution, original revision links, CC-BY-4.0 notice and a record that conversion modifies the representation.

The four-package CPython 3.11 x64 runtime closure is:

- CTranslate2 4.9.1, MIT; source commit 88e735ac42a2a97c7c10daec4e7ce9db49edf562.
- SentencePiece 0.2.3, Apache-2.0.
- NumPy 2.2.6, BSD.
- PyYAML 6.0.3, MIT.

The adjacent runtime-cp311.lock contains only official PyPI Windows/Linux x86-64 wheel hashes, independently retrieved from each release-file page. It is for --only-binary=:all: --require-hashes --no-deps followed by pip check; no application or source distribution is installed. The controller never installs even those dependencies. Its model-runtime Python and ordinary source client environment must already exist.

Initial conversion and inference both use **float32**, CPU, four intra-operation threads and one inter-operation thread. This avoids adding quantization as an unmeasured variable. The model family label is hplt-v2-opus-en-uk-ct2-float32-1. The HTTP protocol is the already supported explicit local translation adapter; the label is not publisher or weight attestation.

## Actual compatibility gate

The source plan is grounded in the publisher's [training configuration](https://github.com/hplt-project/HPLT-MT-Models/blob/dc8d4bec6de55222b14f715ffc9a3ffc70532189/v2.0/training/config/marian.train.teacher.base.yml) and CTranslate2's [exact Marian converter](https://github.com/OpenNMT/CTranslate2/blob/88e735ac42a2a97c7c10daec4e7ce9db49edf562/python/ctranslate2/converters/marian.py). The declared architecture is Transformer-base. This source inspection is not an executed conversion of the actual checkpoint.

Before conversion, both exact pinned archives must pass bounded member/name/type/size checks. Each NPY header is examined before deserialization; only little-endian float32 tensors and a bounded raw-byte configuration are allowed. Object, structured, string, encrypted, linked, duplicate, traversing, oversized and trailing-payload members are refused. NumPy is then called with explicit allow_pickle=False and the bounded header allowance. The actual numeric tensor inventory, dimensions and finite values are checked.

The embedded Marian configuration must have the reviewed architecture and converter-supported normalization/options. YAML aliases and custom tags are refused. SentencePiece IDs are observed directly, every token→ID→token mapping must be exact, and embedding dimensions must match. A YAML vocabulary is generated from those actual IDs and then parsed by the pinned converter's real load_vocab; all IDs must agree. The published .vocab text is not assumed to be Marian YAML.

The converter's actual installed source blob must be 08f4d4e93c715d84e0239b87ae51d7b0548d7b86. Output is limited to the expected CT2 config, model.bin and shared_vocabulary.json. The saved vocabulary must match every original piece ID, source EOS must be added once by the model configuration, and the worker independently rechecks the converted files. Unsupported actual checkpoint details produce a refusal and retained evidence, not an approximate conversion.

## Ownership, source and evidence

The controller requires the exact selected Git commit, clean executable inventory, unchanged application source tree 0b27803b2fce1f5b19f05d207a040ceb7c72d724 and bootstrap tree f0122ae5349f55ccf39137ca85961e230bfc2212 from d3d61c1. Reused setup/probe/corpus files must retain their exact blobs. An installed application distribution is refused. File-backed and namespace application modules are checked against the committed source.

The existing setup download/HTTPS/size/hash and retained-reader helpers are reused. Input readers remain held through conversion, server, actual service probe and complete native-family cleanup. Generated CT2 bytes receive a current-run digest; that receipt is observed conversion output, not standalone publisher authority or installed-runtime admission.

Conversion and probe run as real owned process families with isolated UTF-8 command lines, raw stdout/stderr files, finite deadlines, byte caps and a disk reserve. The server binds its own ephemeral numeric 127.0.0.1 endpoint and atomically publishes PID+nonce+conversion identity only after model loading. The controller cannot adopt another process's endpoint. Credentials, proxy settings, foreign Python paths and preload settings are not inherited by children. Pending cleanup retains all input/output scopes until the actual owner reports quiescence, including after an interrupted fallback wait. The first operation failure survives secondary hashing, logging and cleanup errors.

The worker preflights the whole source before inference. Segments preserve every original character and separator, obey the publisher's 250-token training-scale boundary, and refuse unbroken over-budget or unrepresentable spans. CT2 input cropping is explicitly disabled. Only a bounded complete EOS result can become a response. There is no literal answer substitution, direction fallback or reference prompt.

## Frozen corpus and separate holdout

The existing corpus blob 38e65befbed5872258cb8a0da12fa882f98d9a25 remains byte-identical: 32 EN→UK and 32 UK→EN cases. A separate eight-pair/sixteen-direction public synthetic holdout is frozen in res09_hplt_holdout.json, SHA256 01a3f05ece4111748d415671d7de7492c34fab8778289fca3248d56fa09c1ea6, before HPLT inference.

The actual TranslationService, DirectTransport, approval, ledger, pause/reopen, source-preserving export and retained response checks are used. Model requests contain selected source slices only. References/checklists are written afterward to evidence. The two inventories and their quality decisions remain separate. Raw requests, responses, timings, source/output hashes, reviews, current-run identities and process settlement records are retained. A bilingual review must assess meaning, Ukrainian versus Russian, numbers/identifiers, additions/omissions, terminology and fluency; unchanged source or a mechanically valid export is not linguistic success.

## Source contracts before any model download

The four complete modules are:

    tests/packaging/test_res09_hplt_models.py
    tests/assistant/test_res09_hplt_worker.py
    tests/packaging/test_res09_hplt_source_qualification.py
    tests/assistant/test_res09_hplt_application_probe.py

They contain 28 planned methods. Small real NPZ and converter-vocabulary fixtures exercise safe parsing; explicit tokenizer/translator doubles exercise budgets and cancellation; a real spawned child verifies failure cleanup. The complete application probe uses a visibly named identity wire fixture and requires NOT_REVIEWED quality, so its coverage is not confused with real inference.

No source/native result is claimed while the executor is unavailable. No workflow or branch is added in this candidate. After source acceptance and independent review, a separate bounded receiver may acquire the exact public data and execute the unchanged 64 plus holdout. Only a reviewed successful quality result can justify a later explicit installed/setup/provider integration.

### Primary runtime references

- [CTranslate2 Marian conversion](https://opennmt.net/CTranslate2/guides/marian.html)
- [CTranslate2 CPU installation](https://opennmt.net/CTranslate2/installation.html)
- [CTranslate2 4.9.1 release files](https://pypi.org/project/ctranslate2/4.9.1/#files)
- [SentencePiece 0.2.3 release files](https://pypi.org/project/sentencepiece/0.2.3/#files)
- [NumPy 2.2.6 release files](https://pypi.org/project/numpy/2.2.6/#files)
- [PyYAML 6.0.3 release files](https://pypi.org/project/PyYAML/6.0.3/#files)

The model process requires CPython **3.11.18 x64** explicitly and records its actual executable byte count/SHA-256, full interpreter version, four exact package versions and the installed Marian converter blob. The executable hash is an observation, not independent publisher admission; the future receiver must authenticate the separately pinned interpreter archive and wheel closure before launching this controller.

Child application probes retain the absolute selected source-client interpreter path when launching. On POSIX, resolving a venv's executable symlink would choose the base interpreter and lose the admitted dependency environment. The existing child-command source contract uses a real temporary venv and a fixture-only module to exercise this boundary; no application is installed.


## Exact installed converter source on each platform

The first source-only run47103865019 passed all28 methods on Linux. Windows
stopped before pytest or any model acquisition because its installed Marian
converter did not match the raw LF Git blob. The original failure remains
retained; its underlying line-ending representation is not inferred from that
exception alone.

The admission now permits exactly two byte representations of the reviewed
Git source: LF and uniform CRLF. It refuses mixed endings, lone carriage
returns and every other content difference. Runtime evidence records both
the actual installed raw Git blob/SHA256 and the independently checked
normalized source Git blob, plus LF/CRLF explicitly. The fixed Windows/Linux
wheel hashes, reviewed converter blob and all weight/config/tensor checks
remain unchanged. A non-line-ending difference still refuses with actual
digest diagnostics. The existing real-converter/vocabulary method exercises
both exact representations and refuses content/mixed/lone-CR changes, keeping
the complete source inventory at28 methods. Correction execution is NOT_RUN.
