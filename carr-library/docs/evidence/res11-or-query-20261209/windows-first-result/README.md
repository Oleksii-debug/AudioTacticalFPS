# First frozen 80-pair-selected OR-query result: FAIL

Run [48333303274](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333303274), job148407385932, tested exact source `f28ea640cab904bbaec4e8f659109cff27137539`, tree `eaf999cf2c9f65a1ea3000aa45cea07a51c0f5ae`. Artifact16298993728 was downloaded once and its ZIP SHA256 verified as `386d3b8b01a2201d9c098242f48a4a5d0fde363bfd7c8fb241390d0987c2e30e`.

All 117 source contracts passed. All three native model processes completed; exact source, model, runtime, original MiniLM ordering, complete-pair, metric and quotation checks passed. Native outbound policy was active before and after inference, and owned firewall cleanup passed. The job correctly failed when the unchanged numeric topic prerequisite rejected positive-query recall/MRR losses.

The profile remains exactly the separate 80-pair selector result: BGE >= **-3.7381036281585693 OR MiniLM >= 0.6326559498999541**, preserving the full original .25 eligible ordering. No threshold was changed after this result.

| Topic axis | Recall | MRR | Precision@5 | Topic false positives |
| --- | ---: | ---: | ---: | ---: |
| Gold | .944444 | .944444 | .566667 | 0/6 |
| Morphology topic | .96875 | 1 | .775 | 0/8 |
| Frozen edition topic | .5625 | .95 | .45 | 0/4 |
| Pooled negatives | — | — | — | **0/18** |

## Exact reasons the unchanged guard fails

The original reference is #3606 source1b47041e, run48290860519, immutable reference SHA256 `444468db431c8654cf95dbf482860ead676c89bc883426f6c725c94954af9ece`.

- Gold SK ordinal12 is a complete miss. Overall recall/MRR lose1/18=.055556; SK recall/MRR lose1/6=.166667. Both exceed the unchanged .05 limit.
- Frozen-topic SK ordinal5 is a complete miss. SK recall falls from .607143 to .535714 (loss .071429), and SK MRR from1 to .857143 (loss .142857). Both exceed .05.
- Morphology-topic positive metrics remain exactly at the original reference. Its SK ordinal19 partial edition recall (.5 for that case) is inherited, not a new loss.
- The previous BGE-only candidate's UK gold ordinal10 miss is restored, but the new SK misses still reject this profile.
- All individual and pooled topic FPR limits pass. This does not cancel the required positive-retention limits.

Gold SK12 had seven eligible MiniLM windows, true maximum cosine .5854908207776655, and seven complete BGE pair evaluations without a passing witness. Frozen SK5 had eight eligible windows, maximum cosine .48444262175864744, and eight complete BGE evaluations without a passing witness. Both had real warm cache hits (24 and16 respectively); no warm-cache score was omitted. The raw report deliberately records only an admitted BGE witness, so no unreported rejected-logit maximum is invented.

The calibration corpus contained UK/EN pairs and no wholly negative queries. Its 100% calibration pair recall did not establish multilingual whole-query retention. This observed failure is retained, without relabeling cases, altering thresholds, changing source gates or exposing the fresh cohort.

## Resources and evidence limits

Native process peak working sets were 2,050,809,856bytes (gold), 2,061,549,568bytes (morphology), and 2,062,712,832bytes (frozen topic). Complete evaluation elapsed times including model load were18.318s,17.471s and29.505s. These are measurements of the whole respective Windows inference processes, not universal memory or latency bounds. Native connection attempts remain NOT_MEASURED; the evidence establishes enforced process policy, not packet capture.

The raw/ directory preserves all28 original text artifacts byte-for-byte, including empty stderr files, execution receipts, all three full per-case reports, source tests, source/profile proof, firewall receipts and the failed prerequisite result. independent-audit.json recomputes metric receipts, immutable-reference losses and the same six violations without any new model inference.

This is a failed three-topic prerequisite diagnostic. Ordinary five-axis qualification, the untouched cohort, product integration and model activation were not performed by this run. Earlier BGE and calibration failures remain in their original evidence directories. No retry follows this result.
