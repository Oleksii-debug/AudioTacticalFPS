# RES-02 integration qualification

Integrated merge: `b85ee02b90920cc148b0b199ea48c9e829c180fc` (PR #2937). Candidate `9c5cefb070c1acfacd78e92e05fe212549e03496`: Windows run 47755296409, 5243 PASS / 91 unique modules, native 32/64/48, actual SAPI5 en-US. Baseline 614acc5e1a9354d38059e0feaee1929d4ebd33b6: 14 reproduced production failures; 18 new candidate cases pass. Both changed blobs match merged source. This document changes no production code.

Separate NVDA diagnostic run 47755639678 on 800d4c3cb727cf183ad854f0a905b06171596824: 106 source contracts, 348 source regressions, 95 reader provider and 12 research provider checks passed; signed Scream.sys prerequisite UnknownError, actual NVDA NOT_RUN, signing policy unchanged. Canonical VB-CABLE acceptance must be reconciled as a complete verified support chain, not through signature bypass.

Post-merge source qualification: pending. No final application build/install or manual acceptance claimed.
