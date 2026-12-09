# RES-09 — independent byte-level archive audit, 2026-12-03

Status: DONE for the evidence audit only. Product linguistic acceptance remains FAIL; new inference, human review and final installed desktop/NVDA are NOT_RUN.

Base at analysis: 9cf10b2e68fbad0f4b62d29578b1cd3e90add984. Branch parent: cbf7c1206b1d690958175687df01258e2bf3c8b2. The previously accepted production merge #1656 is a3e683926603e4c547cdfaf55823e6cbb097a88a; no production code is changed here.

## Independently downloaded archives

- HPLT [run 47125643603](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47125643603), artifact 15730414521, 386754 bytes, SHA-256 2826a0e7cb581d6c6208f043644512d7d7d715bbb0bb1ef1e24aba707d17cc9b. Product 6bf52209ed942f98a3a2075b8ffe415fb5ae0d71, controller 07c035ce0ca254f9f02b54be228cecbab7698135.
- Qwen [run 47093418814](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47093418814), artifact 15716172234, 371180 bytes, SHA-256 862c534c28ea47f6bb0b962b52bef20f4f581d7fb3bce0aff2cd5e723a8e03ae. Product 9a3829501a6dfa1d56daaabd8598fb49fe120f52, controller 3a69a52cedea0b49f0d6e4c4ddefc44e909f8964.

Both ZIP digests matched GitHub metadata, CRC verification succeeded and duplicate members were absent.

## Actual independent audit

| Scope | Result |
| --- | --- |
| HPLT retained-original member hashes and lengths | 352/352 |
| HPLT exact public pairs, line/JSON/source/derivative hashes | 80/80, 40 per direction |
| HPLT export groups, all provenance-listed file hashes and exact structured reconstruction of originals and derivatives | 18/18 |
| HPLT structured sections bound to chunk hashes | 420/420 |
| HPLT actual POST / trace / operation hash multiset | 88/88 |
| Qwen inventory member hashes and lengths | 265/265 |
| Qwen pair files bound to experiment rows | 78/78 |
| Qwen raw request/response pairs bound to call receipts | 87/87 |
| Qwen variant inputs equal to actual HPLT corpus | 78/78 (26 distinct inputs) |

HPLT source identity before/after matched; source lock and original model fingerprints are retained in the runtime-control receipt. HPLT CTranslate2 4.9.1, SentencePiece 0.2.3, CPU float32, CPython 3.11.18 on Windows. The reviewed source worker uses beam_size=4. The source lock at product 6bf52209ed942f98a3a2075b8ffe415fb5ae0d71 (Git blob aa5226c7daae2f6ec49d76acd76901b9b8fc0a58) declares CC-BY-4.0, revisions EN→UK 96dd95196d381304e0127be1917f7180c565ed4c and UK→EN d99972f6c264208bad811c8e836557cc0e511362; both 307935566-byte model fingerprints and the 1642012-byte shared tokenizer fingerprint match the archived conversion provenance. Independent upstream license page retrieval did not succeed; do not infer release clearance. Qwen asset fingerprints before/after matched in the experiment receipt. No model weights are contained in these ZIPs; independent re-hashing of the weights or distribution clearance is NOT_RUN.

The retained HPLT export provenance describes a numeric loopback endpoint and zero remote reservation, not OS-level egress or electricity cost verification. Application export hashes and trace identity demonstrate retention and cross-link integrity for this evidence, not universal recovery correctness.

## Cross-model quality counterexamples

All 26 shared source cases were checked for input identity across three Qwen arms. The following directly visible outputs establish that automatic selection of either family would not resolve every error:

- EN→UK Q004: HPLT turns mechanical spring into season; all three Qwen arms lose the mechanical-part meaning.
- EN→UK Q029: HPLT translates birds as mechanical cranes; all Qwen arms likewise fail to convey birds over wetlands.
- UK→EN Q004/Q028/Q029: HPLT preserves spring/season, construction cranes and birds in these cases; Qwen changes season, cranes to faucets, and birds to crane flies respectively.
- EN→UK Q018: HPLT uses discoloration, Qwen A/C delay, B damping. This is a targeted comparison, not a basis for a global superiority claim.

HPLT's earlier AI semantic review of all 80 actual pairs is retained at da94a69dcc734f2bda2a9180b712f98a13170c90 (20 definite errors and 12 concerns). [Original review](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/da94a69dcc734f2bda2a9180b712f98a13170c90/carr-library/docs/acceptance/hplt-actual80-20261203/README.md). No model registration, lock promotion, automatic fallback, output edits or changed decoding are authorized by this audit.

## Reproduction

Download the two original GitHub Actions ZIPs above as res09-hplt-actual80.zip and res09-qwen-actual78.zip into the parent directory of this evidence directory. From this evidence directory run `python -B audit.py ../res09-hplt-actual80.zip ../res09-qwen-actual78.zip` and `python -B -m unittest -v test_audit`. Local execution completed successfully, including seven unittest methods (archive alteration, duplicate member, incorrect hash/length, changed source/derivative and positive archive comparisons).

Exact audit.py SHA-256 adde2ae91f37d83c3759167a50ad2f6d52591f4de4a3000bf13ac7dfec41359d; test_audit.py SHA-256 a81833fa2eb451fd304e977d9e94b8b102d298fc0c4e6030f0418e1914691041; result.json SHA-256 9cbe7bba80c48038b90042fe9ed740243d0a5503832d100ddf8493aef529f9c3.

The controller receipts and AI review are historical source-runtime evidence. This review does not certify human translation quality, source contracts on the branch parent, native UI or a final application. Next: qualify an alternative exact local model or controlled context/terminology experiment, keep a separate blind holdout, and require human bilingual/native UI acceptance.
