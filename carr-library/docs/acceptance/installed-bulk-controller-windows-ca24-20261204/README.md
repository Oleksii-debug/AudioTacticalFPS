# Windows27 contracts passed; original-M reader failed

Source `ca24be4a73c6d2519556a0989aa1abe9f0033e9b`, tree `8e6a890ebcd681627f6efd17a0b06689fb2aac56`.

Actual run **47361725494**, job **145140752201**, attempt1 finished **FAILURE**. Step7 completed all27 named controller contracts, final `Ran 27 tests in 4.883s / OK`, and the strict source/owned-process gate. The independent original-artifact reader in step8 failed with **Artifact download HTTP415** after2.593 seconds. These are separate results.

The complete original job and raw terminal run/jobs APIs are retained. All27 names were independently matched to the pinned test module; the exact timestamped/ANSI console excerpt and actual runtime JSON are included. CPython3.11.9 x64, pytest9.0.2, default utf8_mode0. Expected nested rejection tests are preserved as original output and are not miscounted as outer failures.

The reader successfully verified original M source/run/job/artifact metadata, then failed before archive bytes, CRCs, member contents or numbered base64 chunks were emitted. Consequently the first installed F remains unresolved. No stronger cause is inferred from HTTP415 alone.

Artifact15855448148 (8,865B, reported SHA256ad347227130039eee8af499831660bd2f8bd00e97105ce4dd03eaef90051288d) was downloaded once to a connector file reference. Its bytes/members were not independently decoded because the executor remained unavailable. Actual source.json/invocation.json/qualification.json are therefore supported here by the successful fixed workflow gate and original console, without inventing extracted copies.

No application installation, model execution, full6610 run, repeated qualification or ref mutation was performed by this evidence observer.
