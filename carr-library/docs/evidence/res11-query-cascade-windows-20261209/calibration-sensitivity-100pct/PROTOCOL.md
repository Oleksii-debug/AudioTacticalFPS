# Calibration-only sensitivity analysis: preserve every labeled positive pair

Declared on 2026-12-09 before executing this analysis of the retained 80 raw
calibration scores. This is a post-results policy analysis: the original 95%
calibration result and the original regression outcomes are already known.
It is not a retroactive preregistration, an amendment to the original protocol,
a production setting, or an acceptance evaluation.

## Fixed inputs

- Original fixture SHA256: `78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e`.
- Original raw scores SHA256: `5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f`.
- Original 95% protocol SHA256: `9cf02a6a0f85643035d8c0c45b1ca617663cbedc4b029eaa91ee883b81302a02`.
- Original selector SHA256: `261fdb4251fb1cd9e6db2cc1a9f7e5a079aaee35d4eec300bf029fbf62222014`.
- Original selection SHA256: `ebd11db879e8f90876cfd87bf47da3fecbc04cb3fc1d77882b0d77ed97242702`.

Keep all labels, pair identities, languages, raw finite logits, and model/runtime
identity unchanged. Join by pair ID and verify all language and label fields.
Require exactly 40 positive and 40 negative pairs, with 20 of each per query
language and 10 of each in each UK/EN language direction. No inference, model
acquisition, production source edit, original-regression rescoring, or fresh
acceptance fixture access is allowed.

## One declared comparison

Admission remains `logit >= threshold`, including equality. Consider every
distinct observed finite logit. A candidate is feasible only if it admits every
labeled positive pair separately for Ukrainian queries and English queries.
Among feasible candidates choose the smallest total negative-pair admission
count; break ties by the highest threshold. Use integer counts for feasibility.

Independently recompute the original 95% rule and require that its selected
threshold agrees with the retained original selection. Report the two policies'
positive recall, negative admission, and returned precision overall, by query
language, and by language direction. Report every pair whose admission changes.
Record the complete compact candidate table for the 100% constraint.

With a single monotonic global threshold, the largest feasible threshold for
100% positive recall is the lowest positive-pair logit. This gives a direct
arithmetic cross-check of the exhaustive selection. The rule is fixed before
this computation; no alternative percent target, language-specific threshold,
label revision, or second candidate will be selected in this analysis.

## Interpretation limits

The motivation for this policy is broad research discovery: withholding a useful
source can be more costly than displaying a neighboring-topic result. A sample
constraint admitting every labeled positive makes that tradeoff explicit, while
the measured negative admission shows its cost. The original 95% policy instead
permitted one miss per language to reduce negative admission. Neither policy is
inherently a product acceptance standard.

This analysis cannot establish a 100% recall guarantee outside these 40 correlated
positive pairs, nor calibrate the complete MiniLM plus any-witness query rule.
It cannot establish that the previously observed Ukrainian gold miss changes.
Selecting a revised production threshold simply because that case failed would
be output-driven tuning. Any later candidate decision must be justified by the
research-discovery objective and assessed against the unchanged original and
unseen acceptance requirements. All original failures and the original 95%
selection remain authoritative records of their own executions.
