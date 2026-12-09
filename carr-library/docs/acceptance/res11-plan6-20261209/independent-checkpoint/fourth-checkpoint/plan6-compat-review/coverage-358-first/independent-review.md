# Ordinary MiniLM .435/.30/.25 — independent prerequisite acceptance

**Accepted: the first exact ordinary Windows calibration confirmation and all five original retrieval prerequisites. Independent qualification and final receiver composition remain open.**

## Exact executed source and primary evidence

Source `3587645895424e9fcd2188468f3eae6855b8f481`, tree `c8377b9fe4087594ed6661e89bc450dc774cce5d`, parent `163c596a995579f10658dbf4dd8615a18c66ce6c`. [Run 48333477782](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333477782), attempt 1, native job `148408012272`, SUCCESS. Commit time is 2026-12-09 15:12:58 UTC; the run began 15:13:02 UTC and completed 15:16:23 UTC.

Artifact `16298638899` was downloaded and independently verified: **42,546 bytes**, ZIP SHA256 `70bd9096e5e0e12f5fba3f81759ae10b3e07df11e3110ffc00b011fe24bcc195`. All **34 original files**, complete job log and API metadata are preserved. No inference or CI was rerun for this review.

## Reproducible development choice

The fixed profile is **whole-query similarity .435, same-window bigram coverage .30, and original per-hit similarity .25**. It uses the approved MiniLM, original source identities and diverse ordering. The production change from the parent is only the query-floor constant `.40 → .435`; no new model, vocabulary, allocator, batch rule or ranking change ships.

The 564-byte refinement protocol hashes to `2a265ba5ba7b1c2218d3cba77a650732e3cd31a3c04c33b8e5012d8f834228af`; the retained 21,287-byte actual-model development probe hashes to `43d1ff09979425a93111d777a075058d29eb15adb481f6f350d08e4c5db15885`. All 24 row languages and positive labels independently match the unchanged calibration fixture `3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683`. The input contains at most four original eligible windows in descending query-cosine order. Higher query floors can only remove members of that same prefix.

Independent arithmetic reproduces the complete fixed grid:

| Query floors | Positive queries retained | Negative queries admitted | Eligibility |
|---|---:|---:|---|
| .400, .405, .410, .415, .420, .425, .430 | 12/12 | 4/12 | Eligible |
| .435, .440, .445 | 12/12 | 3/12 | Eligible |
| .450 | 11/12 | 3/12 | Rejected by positive retention |

The existing selector retains recall/MRR overall and per language, minimizes false admissions, preserves the tied original precision and chooses the smallest floor. It therefore selects **.435** using only development data. Twelve retained positives imply 4/4 in every language; losing even one exceeds the fixed .05 loss allowance. The implementation and reproduction script accept no legacy or untouched input when choosing that value.

The ordinary native confirmation independently reproduces all 24 development admission decisions, 12/12 positives and 3/12 negatives. Every admitted returned-document ordinal list also matches the original `.25` baseline from the independently verified f02 execution. Neither native results nor failed original queries change the selected floor.

**Provenance boundary:** publication of the exact profile before this native run is directly established by source358, checkout identity and run timing. The source also records the author's attestation that refinement was declared before the earlier local .435 regression. Protocol and that earlier development result were published together, so this review cannot independently timestamp their local creation order or establish a universal access history. It verifies the retained selector and its development-only numerical inputs. The original fixtures remain development/regression evidence; fresh acceptance remains required.

## Original metrics independently recomputed

All six raw receipts recompute successfully against their exact fixtures. The full saved legacy-gate JSON is reproduced exactly, with no failures. **All 40 original positive recall/MRR comparisons are unchanged**: five axes × overall/UK/EN/SK × two metrics. Both topic/answer paired rankings match.

| Axis | Recall | MRR | Precision@5 | nDCG | Negative queries with results | P50 ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Gold | 1 | 1 | .600 | 1 | 0/6 | 333.877 | 565.992 |
| Morphology topic | .96875 | 1 | .775 | .970268 | 0/8 | 239.128 | 600.333 |
| Morphology answer | .875 | .8125 | .275 | .797902 | 8/16 | 239.262 | 595.100 |
| Frozen edition topic | .5875 | 1 | .470 | .609425 | 0/4 | 391.169 | 632.374 |
| Frozen edition answer | 1 | .95 | .200 | .961678 | 4/8 | 392.970 | 677.755 |
| Development calibration | 1 | 1 | .600 | .986747 | 3/12 | 231.784 | 764.308 |

The three topic axes have pooled false-positive rate **0/18**, under the unchanged .10 limit; each also passes .25, and every required loss is zero under .05. All edition metrics retain their original denominators. In particular, frozen-topic recall .5875 remains visible; it is not changed to a work-level metric. Original answer false positives **8/16 and 4/8 remain** and do not establish factual answer support.

Times are actual sequential source-search measurements, with possible cache warming and model load excluded. They are not new final-candidate or installed-application measurements. Complete original values, per-language metrics and all forty comparisons are in JSON and raw receipts.

## Execution identity and limits

The evaluator creates the ordinary `OfflineSemanticRanker(model_dir)` and passes it into the real `LibraryApp`; each query calls real `app.search`. All diagnostic overrides are false. Instrumentation blocks sockets and observes the real rank call; it does not replace scores or decisions. The source uses its ordinary full-text embedding batch of 16 and phrase batch of 8. The earlier Linux development arena/batch overrides are absent here.

All six receipts match exact source bytes for the evaluator and **nine runtime modules**, plus the approved sealed MiniLM inventory and model identity. FastEmbed 0.9.1, ONNX Runtime 1.32.0, tokenizers 0.23.3 and NumPy 2.3.5 match installed dependencies. CPU provider and two threads are explicit. Original source checks pass, including reopened original context/copy checks performed by the real harness. All five external process records bind the correct fixture/report hashes and exit zero.

Both actual interpreter programs are covered by the same two owned outbound rules before and after inference. Cleanup verifies removal of owned rules and restoration of original firewall profiles. Attempted native network activity remains **NOT_MEASURED**; this review does not claim zero attempts.

## Finite next step

Reuse this existing MiniLM candidate and its owner. Keep the two failed BGE lineages inactive and preserve their first outputs. A new combined calibration, duplicate inference engine or additional selector is unnecessary for this result.

The executed source predates the final ranking-aware receiver composition. Preserve current ranking validation/forwarding together with the donor admission/coverage/cache/token checks, bind the final source, and follow the existing frozen independent-cohort protocol. This receipt does not mark D12-B, grounded answers, an installed build or whole Plan 6 DONE. No unseen labels or outputs were read, and no new inference, CI, threshold, corpus, product edit or remote ref change was made.
