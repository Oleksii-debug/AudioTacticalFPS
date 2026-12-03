# Actual HPLT readiness refusal after the observed dtype correction

Product e132e4c99a66b2941668d6d960fcfe0a83be4fb6 was executed independently.
The Linux source job 144297049942 in run 47118825256 passed all four complete
modules, 28 cases, zero failures or skips. The standalone Windows source job
is deliberately NOT_COLLECTED in this checkpoint.

Actual Windows runtime job 144297069417 in run 47118830252 first passed its own
complete 28 source cases and six controller cases. It then failed with the
original ValueError: Readiness is not from this exact bound child. The full
original primary log and unmodified provenance JSON frame are retained.
The original artifact contains a converted receipt and server-ready document;
their exact contents still require the separate read-only collector.

No probe process or translation output was produced. The expected leader PID
was not saved by this original qualifier on failure, so these bytes cannot
alone prove which readiness predicate differed. A Windows venv redirector is
a possible mechanism supported by CPython's source, not an observed cause.
The exact bound-child guard must remain enforced until the actual operands
and ownership evidence are examined.

Earlier dtype-refusal and metadata-only evidence remain in the parent chain.
Neither conversion-file presence nor source-test success is language quality,
installed-runtime admission, or a complete application path.
