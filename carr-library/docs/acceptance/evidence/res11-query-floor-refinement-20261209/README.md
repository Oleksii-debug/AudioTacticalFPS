# Preregistered query-floor refinement

The integrator declared a uniform .005 refinement of the calibration-selected
coarse [.40, .45] interval, retaining the existing .30 bigram gate. The original
recall/MRR loss guard, negative FPR objective, precision tie-break and preference
for the smallest eligible floor remain unchanged. No legacy query or new
qualification label chooses the floor.

Calibration selects **.435**: .400–.430 retain twelve positives and admit four
negatives; .435, .440 and .445 retain twelve positives and admit three negatives;
.450 loses a positive. All source rankings and the .25 hit cutoff stay unchanged.
The protocol SHA256 is
`2a265ba5ba7b1c2218d3cba77a650732e3cd31a3c04c33b8e5012d8f834228af`.
`reproduce.py` independently recomputes the frozen arithmetic from the exact
retained actual-model bigram calibration probe.

The equal-weight geometric-confidence alternative also retained twelve positives
and three negatives on this calibration. Before any new legacy inference, the
tie rule preferred the existing query+bigram profile because it introduces no
additional embedding channel. That alternative's complete calibration is retained
in `joint-confidence-alternative.json`; it is not the selected implementation.

The mandatory isolated-unit experiment had improved calibration but failed the
full legacy regression (one positive lost, FPR still2/18). Its failure is retained
in `failed-unit-regression.json` and local checkpoint
`7a9ea06e47367968478aa557b77037668e5b860e`; that default is not part of this candidate.
The raw/residual contextual-token experiment gave no calibration FPR improvement
while retaining all positives; its protocol, full grid, hashes and disposition
are retained in `rejected-contextual-summary.json`. No contextual channel ships.

All prototype allocator/batch differences remain explicit in their original
receipts. Ordinary native Windows calibration and all five original axes must
confirm the narrow .435/.30/.25 product profile before an untouched cohort may
run. Original source checks, acceptance limits, failed historical receipts and
the 2000 ms untouched-cohort p95 limit are unchanged.

## First complete development execution after freeze

The fixed .435/.30/.25 product path completed calibration and all five original
axes in separate processes. Calibration retained all twelve positives and three
negative admissions. Original topical false positives became 0/6, 0/8 and 0/4;
all original positive recall/MRR values were unchanged overall and per language.
Independent receipt arithmetic and paired-ranking comparisons match. The full
regression arithmetic is retained in `development-regression.json`.

This execution explicitly disabled the CPU memory arena and capped ordinary and
phrase embedding batches at eight to fit the Linux development executor. It is
not ordinary native Windows qualification. Source validation passed 728 tests
across the existing sixteen modules with zero failures/skips. Native and fresh
independent qualification remain required.
