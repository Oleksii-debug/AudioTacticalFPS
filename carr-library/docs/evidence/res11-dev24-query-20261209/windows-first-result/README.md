# First dev24-selected BGE query result: FAIL

Run [48334047733](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48334047733), job 148410035806, exact source `493798eefef9182501838093a2992b711931b24b`. Artifact 16301500258 ZIP SHA256 `659dff833e109f6334d58e638f6541ae367dfe1a6945f12dc9ff5847ec7b115c` was verified before extraction.

The separately frozen 24-query UK/EN/SK development selector selected BGE **>= -5.68773078918457**, with MiniLM fallback **disabled**. Profile SHA256 `5d89e968474d5476e5d78cf99e41278bacb994082c92b2e18c77d68645000857`. This was not a revision of the 80-pair-selected OR profile. Independent arithmetic reproduced every one of its 138 calibration candidates and 60 feasible candidates: all 12 positive queries retained, 1/12 negative queries admitted, with original source/order/model/runtime identities matched.

All 175 strict source contracts passed in the actual qualification job. All five original model processes completed, source and metric audits matched, and paired topic/answer returned rankings were identical. Native outbound policy before/after and owned cleanup passed. The unchanged numeric legacy guard returned **FAIL**.

| Axis | Recall | MRR | Precision@5 | Negative queries with results |
| --- | ---: | ---: | ---: | ---: |
| Gold | .944444 | .944444 | .566667 | 0/6 |
| Morphology topic | .96875 | 1 | .775 | 0/8 |
| Frozen edition topic | .5875 | 1 | .47 | 0/4 |
| Morphology answer diagnostics | .875 | .8125 | .275 | 8/16 |
| Frozen edition answer diagnostics | 1 | .95 | .2 | 4/8 |

Gold UK ordinal 10 is a complete miss. Overall recall/MRR lose 1/18=.055556, and UK recall/MRR lose 1/6=.166667 against immutable #3606. Both exceed the unchanged .05 positive-retention limit. The other topic metrics match the reference, and all 18 topic negatives are rejected. The answer-axis diagnostics remain separate; useful topic sources do not certify a requested factual answer.

The raw/ directory preserves all 37 original text artifacts, including all five complete receipts, every native execution receipt, empty stderr files, selected profile, protocols, source tests, native policy/cleanup and the first failed numeric gate. independent-audit.json independently recomputes all five metric receipts, both paired rankings and the original four guard violations without model inference. development-audit.json preserves the separate calibration review and first-result provenance.

No threshold or fixture was changed after this result. This failed profile is not promoted, superseded or made passing by later development. No fresh cohort or production activation occurs in this evidence package.
