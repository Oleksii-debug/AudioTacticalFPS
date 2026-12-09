# RES-09 — historical paired quality audit, 2026-12-02

DONE: independent, read-only re-verification of two pinned synthetic evidence archives, paired source/reference equality, and preliminary comparative AI review. This is not a new inference run, a production translator, or a release gate. The audit is independent of the evolving product candidate #934.

## Exact provenance

- Argos: [run 46694756914](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46694756914), [artifact 15511798159](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46694756914/artifacts/15511798159), source c2d535f640b4fcd80d40b6039a949e4319ae20a6, product tree ecd9b9585d96d4ecd433fb0fb52ce1bc2796c6a1. ZIP SHA-256 c2e80cdc9fef5d80e7aaab3fac6fb6270fa92a50faf63fa2b811f4504b262507.
- HPLT: [run 46737724688](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46737724688), [artifact 15534169807](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46737724688/artifacts/15534169807), source 89deab62a165b32577c090c1355be776f7f8b6ce, product tree 0f7622a9d6c8779fc0dbcbaac7115d73779bc5ef. ZIP SHA-256 651bb339ee4d1687dabd527a45c205a4aa7a45be4a1a9665e907c5e3c4b2a3bb.

Both ZIP pins and CRC verified. 24 export hashes, 4 review hashes, 256 source/derivative hashes across 128 rows, 162 observed response hashes and 162 operation IDs (unique within run/direction), 714 exact literal sections. Review rows are independently bound to actual exported structured source and derivative frames; all 64 paired cases have identical IDs, source text, SHA-256, reference and checklist. Both installed-before/after manifests are byte-identical within each run. Historical local language catalogs advertise en and uk with both directions; provenance reports zero remote reservation, not zero operating cost. HPLT's historical runtime job concluded success and log records 98 source tests PASS and actual direct CT2 plus loopback smoke. This evidence is not transferable to #934 or current handoff.

| Direction | Argos requests / source chars | HPLT requests / source chars | Argos exact ID checks | HPLT exact ID checks |
|---|---:|---:|---:|---:|
| en-uk | 39 / 9952 | 42 / 10065 | 1/2 | 1/2 |
| uk-en | 39 / 9437 | 42 / 9557 | 0/2 | 1/2 |

The two runs differ in product SHA, total document composition and inline protection. Pairing frozen cases is meaningful for review, not a controlled same-runtime A/B benchmark.

## Model identity and rights boundary

HPLT v2.0 OPUS CT2 int8 diagnostic wrappers (not official Argos packages), LibreTranslate 1.10.0, argos-translate-lt 1.12.1, CTranslate2 4.9.1, SentencePiece 0.2.3, MiniSBD 0.9.5, ONNX Runtime 1.32.0. Archived installed inventory records:

- en-uk: mults/hplt-translate-en-uk-ct2-int8 revision 6e8a680d22fd557ee08b77cdd657ff1e488f42f6, model.bin SHA-256 4d32eb2af5ee22817f5ff025c6092c2949603520d37bb49f344fc957059046c2.
- uk-en: mults/hplt-translate-uk-en-ct2-int8 revision c2a0b79629e5a02059677292ed7838963216cdc7, model.bin SHA-256 a418977df2fd300f81ab5e629d3232a363c102515ce1c3aac419b96c7a9cc686.
- Shared SentencePiece SHA-256 a57065267cdc1d75d64780a5286cd4d1279b4a037bab11540f61ed3989155238.
- Archived notices and public upstream cards declare CC-BY-4.0: https://huggingface.co/HPLT/translate-en-uk-v2.0-hplt_opus and https://huggingface.co/HPLT/translate-uk-en-v2.0-hplt_opus. Exact remote revision readback was unavailable in this run; no weight files downloaded. Keep attribution and review conversion provenance, all runtime/model component rights separately. Distribution NOT_CLEARED, loaded-weight independent attestation NOT_RUN. Argos exact package pins and rights review remain in donor #631.

## Linguistic review: FAIL in both directions for both historical model pairs

HPLT improves several actual Argos outputs: Q001 en-uk correctly distinguishes bank and river bank; Q011 uk-en keeps Mykola rather than Miro; Q018 uk-en uses resonance/damping rather than refraction/deflection; Q031 en-uk preserves both observation counts. It correctly preserves QX-17 in both directions, but A_B-09 is corrupted in both directions. The explicitly marked inline protection in the HPLT historical run is separate; do not infer general exact-token accuracy.

Remaining HPLT material defects include:

- en-uk Q004 mechanical spring -> Весна прорвалася; Q007 seventeen -> семи; Q018 damping -> знебарвлення; Q023 record -> рекорд; Q025 turn volume down -> Переверніть гучність; Q029 birds -> Крани; Q030 unfinished -> недоступному.
- uk-en Q003 lightweight bag -> easy; Q007 passed verification -> were tested; Q012 Petro -> Petrov; Q014 failed verification -> not checked; Q022 draft -> drawn; Q030 unfinished -> unused.

Preliminary AI content review of all 64 HPLT outputs: en-uk 13 MATERIAL / 4 EDIT / 15 no obvious material defect; uk-en 9 MATERIAL / 5 EDIT / 18 no obvious material defect. These labels are review triage, not a human quality score or certification. Keep professional acceptance FAIL; do not modify frozen references to make a run green. Do not silently rewrite model outputs. Compare additional reviewed local models (existing MADLAD diagnostic branch, not another parallel implementation) on the same corpus and exact current product SHA.

## Reproduce

Download the two named artifacts through their GitHub run pages (do not commit archives). Rename them res09-argos-evidence.zip and res09-hplt-evidence.zip in a disposable evidence directory. Run from this directory containing the scripts:

    python verify_comparison.py /path/to/evidence/res09-argos-evidence.zip /path/to/evidence/res09-hplt-evidence.zip --json comparison.json

    RES09_EVIDENCE_DIR=/path/to/evidence python -m pytest -q historical_verify_comparison.py

The second command is an opt-in historical artifact suite, intentionally outside the default product testpaths. Local Python 3.13.5: 19 passed in 0.13s, exit 0. Three positive scenarios, 16 negative mutations (wrong archive pin; five incompatible paired-case fields; ten forged review/frame/record variants). Audited script and test blobs: 1cf4f992e7857b1e6bd6ba1a4e43364f420f1f5f and d7584469c9332313dcdfdd9e2af02afffd6ae422. No paid request, application build, install or new model inference.

Full exact #934 candidate pytest, new inference, native Windows/NVDA, independent server egress and loaded-weight attestation, human linguistic review and final distribution clearance remain NOT_RUN/REVIEW_REQUIRED. Git clone DNS failed in current audit environment. The audit does not change application code or the existing model selection.

For source-only synthetic checks (no archives needed): `python -m pytest -q test_portable_audit.py`.
