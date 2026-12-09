# Independent review of explicit selected-edition intent

**APPROVED for composition as generic per-call intent transport** at source `cab982b81db140aa95f3d9ebfc07d65e8b527ea7`, tree `c7d3c1940bb97c0f2e0706f9250b6b94087888b6`, on parent `4ce559a7edd7cc449b2d40d16fc097f32644df28`.

The remote six-file tree equals the tested local donor `1cb2f46ed81733ca9dc5f2aedf449b3047892350`. All six remote Git blob identities, local SHA256 values and sizes match the owner manifest and final source-test receipt. The evidence-only child `bb417a2d8e99b8f8b51f9873ef60eef429c0b26a` retains final and initial source receipts. This reviewer read the complete five production diffs, the surrounding authorization/cursor/cancellation paths and all 301 lines of the new contracts. No source, test or model execution was repeated.

The donor changes **no numerical policy**. Query floor **0.435**, coverage floor **0.30** and hit floor **0.25** remain unchanged. It does not activate the separate development candidate of 0.30 / 0.20, decide quality, or complete D12-B.

## Both ordinary application routes are covered

| Route | Validated intent path | Preserved contract |
|---|---|---|
| Complete search | `LibraryApp.search` → `semantic.search_snapshot` → `search_windowed` → bound rank adapter → `OfflineSemanticRanker.rank` | Stable edition is reauthorized inside the existing read snapshot before being forwarded. Returned source materialization and publication are unchanged. |
| Paged search | Existing `LibraryApp.search_page` validation/cursor binding → copied `pagination.candidates` filters → `_rank` → `search_windowed` → bound rank adapter → `rank` | Every page retains explicit selection. Filtering does not collapse into source-count inference, and callbacks cannot mutate the captured intent. |
| Thematic or model fallback | Existing thematic active/window/hybrid adapters carry the same optional identity | Missing-model and capacity fallbacks retain selected scope, ranking and remaining budget. They do not broaden to sibling or foreign editions. |
| Direct callable backend | `OfflineSemanticRanker.__call__` → `rank` | The callable edge forwards explicit intent. It is not limited to direct calls of `.rank()`. |
| Unscoped search | No selected keyword is sent when intent is `None` | A one-book library remains unscoped. Legacy two-argument backends continue to work for their existing unscoped calls. |

The application still authorizes a stable edition with `get_edition` in the current library transaction. The new helper validates bounded, canonical identifiers and rejects a different edition in the supplied scope. Selected rank calls validate four-field locators and a consistent workspace before token, cache or embedding work. A selected identifier is additional narrowing information, not a substitute for source or revision authority.

The parameter is local to each call. There is no assignment to a ranker's selected-edition field, no temporary mutation of shared thresholds and no deduction from `len(allowed)` or a cache hit. The tests explicitly exercise unscoped → selected → unscoped operation with the same ranker instance.

## Cursor, cancellation and source preservation

`LibraryApp.search_page` is completely AST-identical to the parent. Its existing options already bind explicit `edition_id` into the continuation and reauthorize it on each page. The new downstream transport captures a copy of the admitted filter before progress/cancellation callbacks, then carries that same value into the rank call. Dropping or changing the selection invalidates the cursor before a model call or new action selection is published.

The original shared read transaction, deadline, cancellation callback, remaining timeout, bounded source windows, lexical fallback disclosures, quotation materialization and final selection publication remain. A stopped or failed search continues to preserve previous action selections rather than publish partial replacements. No source/cache/model budget was enlarged.

The added direct-candidate checks are limited to explicit selection. Existing unscoped cancellation/token tests keep their original assertions; the first attempt's two failures from a fake thematic module lacking the new helper are retained. The final implementation imports that helper conditionally for explicit intent, preserving the unscoped module protocol.

## Numerical and ordinary-route AST proof

`ordinary-core-ast-proof.json` records an independent standard-library AST comparison:

- Model construction, approval/seal verification, normalization, exact cosine scoring and cache construction/binding functions are unchanged.
- After removing **only** the new optional parameter and its two explicitly reviewed selected-scope guards, the entire `OfflineSemanticRanker.rank` AST equals the parent. This covers the existing numerical admission, embedding/cache, full-token and cancellation/deadline body.
- After removing **only** one local selection dictionary and its two keyword forwardings, `LibraryApp.search` equals the parent.
- `LibraryApp.search_page` is identical without normalization.
- All five modules retain their previous module-level imports, constants and executable statements. Changes are confined to the declared intent propagation/validation functions.

This structural comparison does not pretend the new selected-scope validation is absent. Its behavior was reviewed directly and is covered by the owner's new finite contracts.

## Exact validation scope

The retained owner run covers 20 existing/new source modules: **457 passed, 0 failed, 1 skipped**, including **43 new contracts**. The one skip is the existing actual approved-tokenizer case requiring `CARR_TEST_MODEL_DIR`; it is explicitly **NOT_RUN locally**, not a passing model test. The elected ordinary model qualification retains that existing gate.

The new contracts cover complete and paged search under both rankings, one-book versus explicit selection, fallback identity/ranking/timeouts, invalid/foreign IDs, the direct callable edge, source-window corroboration, cursor scope changes, callback mutation, invalid selected locators before cache/model work, and unchanged numerical rejection at the original 0.435 floor. No original assertion was modified. Initial setup and first source-attempt failures remain in the evidence directory.

This review repeats no test or inference, adds no release gate, and leaves original/fresh quality criteria unchanged. The separate development result still admits **46/348 negative scopes (13.22%)** and does not establish the unchanged independent **0.10** limit. All first failed quality receipts remain retained.

Primary references: [exact source](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/cab982b81db140aa95f3d9ebfc07d65e8b527ea7), [immutable source evidence](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/bb417a2d8e99b8f8b51f9873ef60eef429c0b26a/carr-library/docs/acceptance/res11-selected-intent-20261209), and [owner handoff](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3652#issuecomment-7558860841).
