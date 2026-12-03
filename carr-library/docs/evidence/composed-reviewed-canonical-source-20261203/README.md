# Reviewed canonical product source gate

This is a source-only candidate for exact product `fbeb864ae99a9b54d9dccad48d2f9230abfbc134` (source tree `21ece602c0e6d8d90312e8e389b4d1d37bb162e4`). It does not build or install the application and does not acquire model weights.

The complete original 300-module inventory from control `4c44d5059ddae29b6e5ee9f3b4c321411dd27fa5` stays in its existing groups and order. Eleven complete modules are appended: the nine reviewed canonical modules, the explicit local-model-step module, and the complete engine module. The latter was absent from the old inventory; no imported fixture or partial selection stands in for its full execution.

| Group | Complete modules |
| --- | ---: |
| Common strict | 267 |
| Linux-only strict | 3 |
| Windows-only strict | 2 |
| Windows media strict | 30 |
| Loopback strict | 5 |
| Mixed platform obligations | 4 |

The unique union is 311; Linux schedules 279 modules and Windows 308. All 302 strict offline modules and five loopback modules retain zero-skip acceptance. The four mixed modules keep exactly the same 56 node IDs: Linux requires 52 passing and four specified skipped cases; Windows requires 41 passing and 15 specified skipped cases. The exact nine receiver boundary tests are copied unchanged and must pass before source phases.

The complete engine module is scheduled only in strict Windows media because it includes two real Flite renders and actual installed SAPI synthesis. The existing authenticated FFmpeg 9.1 proof already requires the `flite` filter, and the unchanged Windows dependency lock supplies comtypes 1.5.0. The new module must still prove the actual SAPI inventory and PCM output; missing capabilities and skips fail this gate. No new package, runtime, model, timeout or skip permission is introduced.

The driver differs from 4c44 only in four inventory-count blocks. The workflow differs only in its receiver name, fresh literal branch, two product commit pins and group-count labels. Runtime provenance, independent checkouts, original logs/JUnit, before/after source checks, all phase/final failure rules, limits and dependency versions remain unchanged. The supplementary source closure is version-pinned; the separate product and numerical locks retain their existing hash checks.

All 64 inherited workflow blobs were fetched and their exact Git identities recomputed. Their complete event blocks exclude `verification/res11-reviewed-canonical-source-20261203`; no completion-triggered receiver exists. Only the new source workflow matches that push. No PR, dispatch or publication has been performed for this candidate.

Actual Python/YAML parsing,311-module execution and native SAPI/Flite outcomes remain **NOT_RUN** until CI. Earlier ed90 source success, the private installed receiver, and the separate OmniVoice two-CPU run retain their original identities and outcomes.
