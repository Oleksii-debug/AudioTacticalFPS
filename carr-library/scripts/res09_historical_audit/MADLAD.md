# RES-09 — MADLAD-400 3B MT historical quality extension

DONE (historical audit scope only, 2026-12-02). This candidate reconciles #972 on fresh handoff 54bf05041688624ea3cd5ff60e5b2b7a1830577f, retaining its README and tests byte-for-byte, and extends the same auditor, not the application translator. The old PR should not be merged independently if this composition is accepted. No change to model selection or production code.

## Evidence

- [Diagnostic run 46759199717](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46759199717), [artifact 15548071803](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46759199717/artifacts/15548071803), diagnostic commit 88b8909b52d8ebc282ad3d45ea5f500492b71113; actual product source 89deab62a165b32577c090c1355be776f7f8b6ce, product tree 0f7622a9d6c8779fc0dbcbaac7115d73779bc5ef (independently confirmed via GitHub).
- Archive SHA-256 1b3fce52cc387339185673f1316610dbd9f1129ee123b49441bb214aef9e6315; ZIP CRC verified. 12 export hashes, 2 quality-sheet hashes, 128 source/output case hashes, 160 response hashes and 160 distinct operation IDs within directions, 444 unchanged literal sections. Source characters 10065 en-uk and 9557 uk-en. One accepted section before resume in each direction; 80 observed POSTs per direction, 80 unique operations; server log likewise records 80 completed inference entries per direction. No additional remote reservation, not zero operating cost.
- Archived component tests: 33 passed; segmentation tests: 19 passed. Historical CPU probe elapsed 367.354 seconds en-uk and 253.479 uk-en; two direct smoke cases successful. New inference NOT_RUN. The archived probe explicitly labels independent loaded-weight attestation and server egress as NOT_RUN.
- Model: Nextcloud-AI/madlad400-3b-mt-ct2-int8, [exact revision aa32bbdeba7880eff2096ec044cb155a340a9400](https://huggingface.co/Nextcloud-AI/madlad400-3b-mt-ct2-int8/tree/aa32bbdeba7880eff2096ec044cb155a340a9400), declared Apache-2.0, CTranslate2 4.9.1, SentencePiece 0.2.3. Five before/after manifest entries identical; model.bin and spiece.model SHA-256 independently match remote pointer metadata on exact revision. Notice bytes match recorded README pin. Weights not downloaded or independently loaded in this session. Distribution NOT_CLEARED; conversion lineage, runtime rights, notices and exact package remain subject to review.

## Quality (historical, same frozen 64 source/reference cases; no controlled same-segmentation A/B)

| Direction | Argos exact IDs | HPLT exact IDs | MADLAD exact IDs | MADLAD preliminary review |
|---|---:|---:|---:|---|
| en-uk | 1/2 | 1/2 | 0/2 | 5 material, 8 edit, 19 no obvious material defect |
| uk-en | 0/2 | 1/2 | 2/2 | 4 material, 6 edit, 22 no obvious material defect |

MADLAD improves mechanical spring/season, the three of seventeen samples and most negations. But en-uk Q023 QX-17 becomes QX- 17; Q024 A_B-09 becomes A_ B- 09; Q032 first paragraph is Russian ("Сначала проверь источник."); Q002 unlocked becomes not closed; Q027 changes past to present. In uk-en Q001 at the bank becomes to the bank; Q011 Mykola becomes Nicholas; Q012 Petro becomes Peter; Q018 response becomes echo. These are preliminary AI triage labels, not human certification. Both directions FAIL professional acceptance. Do not silently normalize arbitrary translated IDs or substitute a reference as output. Protect explicitly marked literal spans through existing structure; model quality requires separate target-language, name/terminology and human review.

## Reproduce

Download three named artifacts. Rename the third res09-madlad.zip. From this script directory:

    python verify_comparison.py /path/res09-argos-evidence.zip /path/res09-hplt-evidence.zip --madlad /path/res09-madlad.zip --json three-way-comparison.json

    RES09_EVIDENCE_DIR=/path RES09_MADLAD_ZIP=/path/res09-madlad.zip RES09_PRIOR_JSON=three-way-comparison.json python -m pytest -q historical_verify_comparison.py historical_verify_madlad.py

Actual local result: 40 passed in 0.21s (19 retained + 21 new, of which 18 negative). Exact tested new blobs: f39eca82e6fe6ff25aaab724aecca77517053227 and be8280f6a25e59477ce0998320856c83863d8328. The third archive and current three-way JSON were re-derived; archives are not committed. All three are opt-in historical evidence, not tests of current application HEAD. No final build/install or paid calls. Full current application suite, exact current runtime, human review and native Windows/NVDA NOT_RUN; professional model gate FAIL.

For source-only synthetic checks (no archives needed): `python -m pytest -q test_portable_audit.py`.
