# RES-09 — Hy-MT3: незалежний аудит і експеримент меж речень (6 грудня 2026)

**DONE — аудит первинного архіву та ізольована перевірка меж.** Це не приймання мовної якості, не заміна моделі та не зміна production checkpoint.

## Точна ідентичність

- [Первинний Windows installed run 47614854688](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47614854688), artifact 15975406200, ZIP 2217944 bytes, SHA-256 `7f650b4b16ba7faea85105e289d69977cc46f3477ac29b4b6df43a208943b186`.
- Actual application `d6678390a033f63452f77255c66375340cb70ba7`, tree `6721bd5dfd03836f3e7daaa25a55c6c2cf5b44c8`.
- [Historical splitter](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/d6678390a033f63452f77255c66375340cb70ba7/carr-library/src/carr_library/assistant/translation_state.py#L159-L186), blob `66cd0e123da15bc93542309098ecdc7130ff8322`.
- Evidence-only branch base `26504560d81e297f0bfa434b9a048a6aa678b795` from resonance/cloud-handoff. The independent installed Hy route is already owned by #2227; no second production adapter or owner branch created.
- Hy-MT3-7B-Q8_0 (8,725,748,608 bytes), pinned Tencent revision `4447cb3fa166b0a9b7219fe942a7fa979ac46423`, recorded model SHA-256 `f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849`. llama.cpp b12774 / build 171527522. [Publisher model card](https://huggingface.co/tencent/Hy-MT3-7B-GGUF) declares Apache-2.0; exact license bytes not present in the text archive (recorded SHA-256 `974b62424d5627567283a4808181293e3ea53894cea7e75341d8e9f5f1b874cc`), so exact legal clearance remains open. Actual weights not independently rehashed here; API attestation false.

## DONE 1 — audit

413 ZIP members, CRC and outer hash PASS. All 412 retained files and 366 diagnostic file hashes match. All 45 application calls (18 EN→UK, 27 UK→EN), including 13 distinct source strings, link to native template/tokenizer/completion (136 native requests in all, including /props). Every completion terminated with eos without truncation. All 45 native response texts equal the application responses; all 45 source/translation/response hashes agree with ordered export receipts. Four source-inventory records covering 6138 files byte-match. Metadata for five original asset hashes/lengths matches the readback metadata; no claim to independent rehash of the absent model files.

Two independent sets of six exported files match recorded SHA-256. Structured document sections reconstruct originals and derivatives exactly. All 20 literal sections preserved; both narration files bind original and derivative. There are 44 and 62 receipts; 61 nonremote receipts preserve source hash and have no response hash. Long documents preserve all 60 mentions of 17, Kyiv/Київ and resonance/резонанс in each direction. Provenance explicitly states zero remote reservation, not measured operating cost.

## DONE 2 — actual quality failure localized

AI/text inspection of the original outputs (not professional bilingual review). Native completion #64 / application #21 (UK→EN) gives “There is a lock in the lock” for “У замку є замок”; the source was a complete paragraph and the raw native completion already contains the semantic error. Neither HTTP bridge nor renderer caused this loss of sense. Professional quality remains NOT_ACCEPTED.

The long EN→UK output contains four occurrences each of “17 спостереження” and “згадується в джерело”, plus inconsistent quotation of the repeated term (41 quoted, 19 unquoted). UK→EN contains twelve “source; The technical” seams. These are counts of repeated artifacts, not 20 independent model errors. Long inputs contain the same sentence pair repeated 60 times; do not generalize to diverse books.

## DONE 3 — experimental boundary preference

The exact historical UTF-8 512-byte splitter replay matches all 39 actual long-paragraph request strings (15 EN→UK, 24 UK→EN); no guessed chunk boundaries. It separates whitespace literally but can end midway through a sentence. The isolated candidate prioritizes nearby punctuation boundaries, with abbreviation checks and the original whitespace/word fallback. Every original byte is preserved. No production changes, no migration of old schema /6 or /7, no acceptance of changed stored approvals.

| Direction | Actual mid-sentence seams | Candidate | Actual requests | Candidate requests | Max candidate bytes |
|---|---:|---:|---:|---:|---:|
| EN→UK | 11 | 0 | 15 | 15 | 512 |
| UK→EN | 12 | 0 | 24 | 30 | 464 |

The candidate removes all 23 measured mid-sentence seams on this exact repeated corpus, at the cost of 6 additional UK→EN requests (+25%). This is a source-side result only. It does not show that the model output improves, nor does it repair application #21, which was not a split paragraph. Sentence punctuation heuristic is not a full multilingual tokenizer. A future admitted new-job splitter would require explicit new checkpoint version and historical /6 /7 compatibility, with a paired actual inference and diverse/held-out corpus.

## Reproduction

Download the original artifact, name it hymt3-installed-47614854688.zip, and place it in the parent directory of these four Python files. Use standard Python 3.11+ without network or package installation:
```sh
python -B audit_hymt3.py ../hymt3-installed-47614854688.zip --json audit.json
python -B sentence_probe.py ../hymt3-installed-47614854688.zip --json sentence-probe.json
python -B -m unittest -v test_audit_hymt3 test_sentence_probe
```
Actual local execution: 28 unittest methods PASS, 0 FAIL/SKIP, 0.645s, including 14 negative audit mutation cases, exact original semantic/seam checks, and 500 deterministic mixed Unicode inputs through each of two splitter policies. Test log SHA-256 `0e2513b25f7a793b4e6f746140d1ef168e3b8421ba2185154daf94d854e67c39`. Audit JSON SHA-256 `abe95b65cc437b918521b7e2752363356cb39d802ba7aeb38c678a07865dcb2a`; probe JSON SHA-256 `d65b187e038f294f3f96bece29b4b5663f067302611e6f24439e5e88f25d0584`. All four published Python Git blob hashes match the locally executed bytes.

NOT_RUN: new inference, native Windows execution, external provider calls, human linguistic review, NVDA, actual model rehash, new production checkpoint integration. No final application build or installation, paid API, original artifact modifications, or release claim.
