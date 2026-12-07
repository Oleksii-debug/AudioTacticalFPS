# RES-02 — source qualification trigger (not a PASS receipt)

Production candidate: `fb11434652b6808508bdfef521fe0ca68a8668a2`, PR #2871, receives exact source and tests from #2856 on current handoff.

This diagnostic branch differs only by this note. Run existing source-only Windows reader qualification. No final application build or install. Full results remain NOT_RUN until the actual job completes; SAPI4, human listening and NVDA remain separate gates.
