# RES-11 Word wire and multilingual source controls

Base: 72e6a5c066e3ed791d8d97134aefd65510379d12. Word records source blob before: 55d40c59289e87fa1af78678f6b3fbb823c6ee50; after: 2295a68b9a00b368a691349fe9ca29f02b32c8fd. The latter is a candidate, not an accepted release.

- Reject non-string JSON object keys at every depth before fingerprinting.
- Require native control story/anchor/note-index geometry to agree with the captured unique endnote range, while allowing consistent renumbering.
- Isolated exact-source-fragment pytest: before 17 failed, 6 passed; after 23 passed. Remote source fragments matched the local fragments (FNV32 before 90db3675/cf4db5ed/d9ab81f3, after d3265409/cf4db5ed/ff03b196). Test blob 69dde677667260a274cf195e44d2424873322b52.
- Added 24 synthetic documents and 24 pre-labelled queries (uk/en/sk, 18 positive, 6 negative, 6 hard distractor documents). Fixture admitted by the existing evaluator's load_gold contract from PR #194; fixture blob ef70d164f2b337b475fd1ef3299ad998b8e7b927, SHA256 fcec3da96b0c744a10ca81f49f6737b077a4e1567e405037330e5a64c9389217. Labels are author-generated and not independently human-validated.
- Real SQLite FTS5 with source-matched thematic search fragments (unchanged source blob 5a526259eb764b2f2a940d491802c4f903344487; FNV32 749fec12/45e9e6c7) and synthetic Passage records: 31 passed. Exact phrase controls 24/24, with original offsets, source hash, revision and locator checked. NFC, cross-page rejection, foreign workspace rejection and cancellation checked. Test blob 146c365a44035b052bebd09da4290b0dcc27254e.
- Separate quality measurement, k=5: 18 positive natural-language queries returned no results (Recall/MRR/Precision/nDCG all 0); 6 negatives returned no results (negative false-positive rate 0). This is a limitation of the strict all-concepts thematic component on this corpus, not a MiniLM measurement. Exact quotation integrity is a separate component result. Do not silently relax the documented matching semantics.
- Environment: Linux, Python 3.13.5, pytest 9.0.2, SQLite 3.46.1. Git clone DNS blocked. Local tests used reconstructed, source-matched fragments rather than a complete checkout. Python socket guards are not proof of OS-wide network isolation.

## Reproduction on a complete source checkout (NOT_RUN here)
```sh
cd carr-library
python -m pytest -q tests/citations/test_res11_word_wire.py tests/search/test_res11_thematic_gold_controls.py
```
PR #194 evaluator is not yet present on this base or assembled #251. After integrating that existing evaluator, use its existing local model-dir interface and the new fixture:
```sh
PYTHONPATH=src python scripts/evaluate_retrieval.py --fixture tests/search/fixtures/res11_retrieval_gold_v1.json --model-dir /path/to/verified/model --k 5
```
NOT_RUN: actual model weights/hash and inference, whole-app retrieval, historical-source attestation, native Word/Zotero, full pytest, native NVDA, final build/install. No model weights found in checked local paths; onnxruntime, fastembed and tokenizers absent. No release gate closed by these component results.
