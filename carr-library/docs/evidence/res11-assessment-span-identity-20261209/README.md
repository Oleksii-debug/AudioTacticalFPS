> Current successor: [wire/4 source qualification](wire4/README.md), based on d064. The evidence below records the earlier a379 wire/3 patch. Integration into the active parent remains pending its deliberate source-freeze step.

# Duplicate assessment span identity — source correction

## Problem and exact change

At source `0aabd47d669eb08b510648dc3fe7056c9815f007`, the duplicate assessment check compared an ordered tuple of span IDs. The same requested part, original source, and span membership could therefore be counted twice by reversing the selected span order. Exact-order duplicates already failed.

The correction sorts only the validated span IDs used in the duplicate-identity key. It neither sorts nor edits the model response, original source spans, citations or persisted notes. Source ownership validation still precedes this comparison. The schema, prompts, provider request identity, one-call ledger, bounds and legacy stored draft contract are unchanged.

## Executed evidence

The six new synthetic real-service cases use the ordinary library, source authentication, local fixture transport, ledger and evidence store. They cover answer and abstain duplicates in both orders, plus genuinely distinct requirements and span membership with save and reopen.

* Unmodified source with these six cases: 4 PASS, 2 FAIL. The two failures are precisely the reversed-span answer and abstain cases.
* Corrected source: 159 PASS, 0 FAIL, 0 ERROR, 0 SKIP across the complete existing research-answer suite, provider research-schema suite and six new cases; 6.67 seconds in the recorded local Python environment.
* Independent reviewer reran the original parser counterexample, independently checked the full before/after XML receipts and verified byte-exact equivalence outside the one identity expression and two comments. Verdict: SCOPED_ACCEPT.

`primary-receipts.json` records exact original XML sizes and hashes. The `.xml.gz.b64` files preserve those original bytes: decode base64, then decompress gzip. The first test-fixture draft exceeded the existing 500-character query limit and failed setup before reaching the product condition; its original receipt is retained separately. The final fixture respects that unchanged limit.

## Limits and receiving

This corrects the documented parser invariant. It does not establish semantic answer quality, independent retrieval quality, D12-B, V3-08, native Windows acceptance or whole Plan 6 completion. No model or new corpus was executed or inspected. The existing #3668 branch-consistency and future multi-source schema work remain independent. Apply this bounded change when composing the next frozen #3668 source, before its next actual qualification; do not relabel an old campaign as a new passing result.
