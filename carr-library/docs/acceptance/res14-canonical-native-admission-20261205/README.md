# DONE — canonical PR admission to the existing RES-14 native vault gate

The accepted provider workflow only admitted pull requests whose base was `resonance/cloud-handoff`. Canonical product pull requests target `carr-library`, so they did not run the complete `test_res14_native_vault_admission.py` suite through that gate. The other canonical vault gate contains only the basic roundtrip.

This change appends `carr-library` to the existing pull-request base list. The original base, all 18 path filters, exact-head checkout, dependency rules, permissions, jobs, strict JUnit validation, time limits and action pins remain byte-identical. It adds no workflow, runner pool, push trigger or model producer.

## Exact source and review

- Base: `c79f05a12c73ff58548533a3fb3efbc160cb4f80`.
- Locally reviewed one-line candidate: `6ac2f7386ee5d95f4d0115040c4e91a29435a4af`.
- Original workflow Git blob: `078bd11b960c1f9af1b731c83c71378d486bd4ed`.
- New workflow Git blob: `fe8bd5cbc89f2f8dc67d371021e0090e7c297ffc`.
- Agent static proof: `static-proof.json`; SHA-256 `d7a4946b8330010b772f0ff1be51450a80bd257b258b629524daadc0194b27fb`.
- Independent exact-byte review: `independent-review.json`; SHA-256 `84502193130ab57cc308484f13843ae3fe977fc8f9173dd412d68304b0ff8978`.

## Acceptance scope

**DONE:** the single-literal workflow repair and independent inverse-byte review. No product tests or new build were needed for this one-line admission change. Actual Windows credential-manager acceptance is **PENDING** execution of the existing native job; this source repair does not assert native, installer, model or whole-product FINAL acceptance.
