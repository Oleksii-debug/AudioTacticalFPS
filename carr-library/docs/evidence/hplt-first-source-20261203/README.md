# Original HPLT source-only Windows refusal and Linux result

Exact control e98745e9007fe4d92ebb1eb4c7d7638dab1194c7 ran product
bb24eb674b8006f7af26616f82fceb6dadd6de4f in run47103865019.

Linux job144244338457 completed all four complete modules:12+7+6+3=28 passed,
zero failures or skips. Windows job144244338863 prepared the fixed CPython3.11.18
and all pinned dependencies successfully, then refused in runtime_info before
running any pytest module: the installed Marian converter's raw Git blob did
not equal reviewed08f4d4e. The original exception does not print the installed
raw hash or line endings. CRLF is a bounded hypothesis, not an observed cause.

Both complete decoded job logs are preserved without rewriting; exact UTF-8
sizes/hashes and artifact metadata are in receipt.json. Artifact ZIP bytes were
not downloaded by this reviewer. No model weights, conversion, inference,
application build or application installation occurred.

Later candidate272a admits only the exact reviewed source encoded as LF or
uniform CRLF, records both actual raw and normalized identities, and still
refuses every content change or mixed/lone-CR representation. Its28-method
source replay is NOT_RUN; this original Linux PASS is not transferred to it.
