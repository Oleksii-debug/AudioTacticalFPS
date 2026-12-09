# Cost of preserving all positive calibration pairs

This is the single post-results sensitivity analysis requested after the fixed
Windows diagnostic. The rule and script were frozen before this calculation.
It is not a change to the original independently declared 95% policy and was
not preregistered before the earlier calibration or regression results.

| Calibration policy | Threshold | Positive pairs admitted | Negative pairs admitted | Returned precision |
|---|---:|---:|---:|---:|
| Original >=95% recall in each query language | -4.850573539733887 | 38/40 (.95) | 12/40 (.30) | .76 |
| Declared 100% recall in each query language | -7.647761344909668 | 40/40 (1.00) | 24/40 (.60) | .625 |

Recovering the two missing positive pairs admits **twelve additional negative
pairs**. Ukrainian negative admission rises from 6/20 to 11/20; English rises
from 6/20 to 13/20. The revised direction FPRs are UK→UK .60, UK→EN .50,
EN→UK .50 and EN→EN .80. All four direction recalls become 1 on this sample.

The selected threshold equals the minimum positive-pair logit, which independently
cross-checks the exhaustive monotonic threshold selection. It is defined by
calibration pair `cal-035` (UK query, English passage); the second newly admitted
positive is `cal-037` (English query, UK passage). Every changed admission and
the complete compact candidate table are retained in `result.json`.

The broad research-discovery rationale for 100% sample positive recall is to
avoid suppressing any labeled useful source in the calibration data. The measured
cost here is twice the original negative admission rate and lower precision.
That is an unfavorable tradeoff for a gate whose current problem is off-topic
admission. This analysis does **not** recommend promoting the lower threshold
merely to rescue a previously observed Ukrainian gold query.

There was no model inference, original-regression rescoring, fresh fixture access,
label edit, source edit, or production setting change. Pair-level calibration
does not certify any-witness query admission, and perfect recall on these 40
correlated positive pairs is not a generalization guarantee. No conclusion
about the known gold miss follows from this analysis.

## Reproduce the arithmetic without models

Use the unchanged calibration directory from source commit
`8acfb8beadc6b282b1bffbea987479d95619915f`:

```bash
python analyze.py \
  --input-directory /path/to/carr-library/docs/evidence/res11-relevance-cascade-20261209/calibration \
  --output result-copy.json
```

The script verifies the five original input/protocol/selector hashes and recomputes
the original selection before performing the one declared 100% comparison.
Its only imports are Python standard-library modules.

Protocol SHA256: `b4cc018d4be1533cb03aec18e941b075fe6f44cad9733e5edf09fb54ff3e91af`.
Analysis script SHA256: `c9b62e96675afd3807dbe15103d2160ff5a5334dbe34b47efb63066bf6ef8301`.
Result SHA256: `04eaf961c961c220e4570bbac7b454f981f65a93c3c0a3174ed796f0308edb34`.
