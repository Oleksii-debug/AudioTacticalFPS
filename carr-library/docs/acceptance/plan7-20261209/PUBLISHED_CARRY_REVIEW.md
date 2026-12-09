# Published Plan 7 composition: e437 endpoint-tree carry

**Verdict: source-only scoped carry PASS; no composition blocker found.**

The current remote metadata for [PR #3650](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3650) was read directly: open, head `e437951ec887fd50fd543606988a66bdeed4b7f0`, receiver/base `7d01f6d5267d76c076377bc1a46768568601d0d3`. The exact published commit and complete tree were independently fetched and verified:

- Published source: `e437951ec887fd50fd543606988a66bdeed4b7f0`.
- Complete tree: `dcbf0376d9ef7a108354e01ed0a72b667b1b8845`.
- Ordered parents: `4c0695796e45a48bc3b06d8bfcfc8c6a1e553e32`, `7d01f6d5267d76c076377bc1a46768568601d0d3`.
- Comparison endpoint: accepted local `347667837606d8fc7f3162038ee6a687277bf8a2`, tree `d194493c37da33a9e40b5eb17aabc8d5c22e2296`.

This compares the two endpoint trees directly. It does not substitute a merge-base PR diff. The earlier unreferenced publication attempt is not treated as published evidence, and no duplicate CI run was dispatched.

## Exact preserved composition

The full published tree equals the newer receiver 7d01 plus the previously reviewed 19-path carry from 347, with only a semantically inert ordering difference in the CI allowlist. Eighteen carry files are byte-identical to 347. The nineteenth, `ci_check.py`, has the same 21 unique `frozenset` values and otherwise identical syntax. Only the adjacent audio-upload/context-gateway entries exchange order.

The shared production files have these identities:

| File | Published Git blob SHA1 | Relation to accepted 347 |
| --- | --- | --- |
| `ui/api_connections.py` | `59129dea2f4fb853893120e3571e01f7241dd06d` | Byte-identical |
| `ui/api_connection_labels.py` | `a2c9c91afcbceafc08083443107f8080a7f3f57c` | Byte-identical |
| `scripts/ci_check.py` | `f7a1dac935297b0878c984cf496f268036ad4dd5` | Same set and remaining syntax; two entries reordered |

The audio modules, all typed-request/controller/recovery handling, adapter indices, static status caption, label union, immutable selected profile, original library, and owner-specific destruction barrier therefore retain the preceding composition acceptance. `translation_dialog.py` is unchanged as well.

The native helper and exact source probe, their contract/receipt checks, and gateway lifetime corrections are all byte-identical to 4c itself:

- `scripts/windows_provider_handoff_smoke.py`: blob `79dcc3e2bb61f9268fdc1c3f2c7e47991b36aba4`.
- `tests/ui/native_res14_provider_translation_smoke.py`: blob `f467bca1efedbb1e0775a024e580390abaf3b149`.
- `tests/ui/test_provider_handoff_probe.py`: blob `1e721d5b0535fabeec3d418cec00ca22cf518d1e`.
- `tests/ui/test_res14_provider_probe_receipt.py`: blob `b22ab76d36d8b22d2a2b226cf7c46862e136dec9`.
- `tests/e2e/test_provider_gateway.py`: blob `ab0ad0784697a912c3b7cf5d14c241058f47fe42`.

This preserves the fresh owned-consent evidence binding and native retirement fixes. It does not claim that a new e437 native run has completed.

## Real differences from 347

There are exactly **11 changed paths**. Ten are byte-identical carry from the newer receiver; the remaining path is the allowlist reordering described above.

| Receiver work | Actual delta |
| --- | --- |
| Provider capability registry, #3686 | New passive `provider_capabilities.py`, its source tests, documentation, and source workflow: four paths. The old provider/audio implementation files are unchanged. |
| RES-02 conversion, #3687 | Conversion locale workflow and native source probe; localized document-format descriptions and conversion dialogs; conversion/UI format tests: six paths. |
| CI allowlist | Two adjacent entries reordered; no entry added or removed relative to 347. |

All 10 substantive extra paths exactly match receiver 7d01. No extra production delta was introduced during this composition. This narrow review establishes faithful carry; it does not replace the registry/conversion tasks' own functional acceptance.

## Evidence and boundary

`verify_published_carry.py` compares full Git path/mode/blob inventories, reconstructs the expected current tree from the newer receiver plus the previously reviewed carry, and verifies all stated identities. Its output is `published-carry-verification.json`, status PASS. Exact shared/native hashes and every differing path are retained there.

The review modified no working-tree file in the project and ran no product tests, models, native scenarios, or external provider calls. Parent-owned fresh source CI remains the runtime evidence path. The earlier dc07 native receipts keep their exact source identity; this review contributes source-level carry acceptance for e437 only.
