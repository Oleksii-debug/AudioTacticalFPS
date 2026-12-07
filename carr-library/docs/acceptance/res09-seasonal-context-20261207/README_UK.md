# RES-09 — targeted seasonal terminology diagnostic (2026-12-07)

This is an isolated opt-in experiment, not a production patch or automatic translation correction.
Prior actual run 47771192493 retained two failures even with general context: spring inspection translated as inspection of a mechanical spring instead of a seasonal inspection, and incorrect Ukrainian agreement of resonance. The exact 483-byte English and 433-byte Ukrainian sources are frozen by SHA-256 from the historical artifact 16038804040.

The six source cases compare baseline and context in the same pinned runtime (12 calls), including identical ambiguous source text with two explicitly opposed meanings. The long source tests target-language terminology and agreement; the short source tests whether length contributes to the error. The Ukrainian controls retain negation and distinguish season from mechanical component. No source or response rewriting, no change to production job numbering, no new model, no paid translation API, no final application compilation or installation. A terminology hint is explicitly supplied as experimental input, not a blind quality evaluation.

Reuse the exact controller blob db8f045386dfac4216cc4133aef6dec15f508502 from 895f5cfc0a6f2c5a14cb51e1cfa63f9bf49aace4; same runtime source c03bda07538abcb40fefd5f7d52c33bffacfab98 as the historical paired experiment for comparability. Workflow derived from #2971 with only diagnostic names/paths changed, retains pinned inputs, hash checks and OS outbound block. This does not certify the current working branch runtime.

Local command: python -B -m unittest -v test_seasonal_probe. Result: 5 PASS, 1 SKIP because the exact controller was unavailable locally. CI must supply RES09_CONTEXT_PROBE. Compare raw outputs, all numeric/negation/control facts and both opposed senses before any change in production. Human linguistic review, actual new inference and current integrated source acceptance: NOT_RUN at submission.
