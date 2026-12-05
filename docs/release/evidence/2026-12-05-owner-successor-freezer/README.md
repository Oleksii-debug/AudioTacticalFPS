# Current source DAG consumer-freezer checkpoint

Status: CODE_CHECKPOINT_ONLY. This commit preserves reviewable source before an execution-host reset. It does not activate an owner or consumer workflow, publish a product, or assert native qualification.

## Exact source

- Derivative: `prepare_consumer_binding.py`, 58195 bytes, SHA-256 `518af1dfab307a0854321896facb9e45569a326e20aa6e8c4f267dde4f8a400b`.
- Original: `prepare_consumer_binding_original.py`, 47448 bytes, SHA-256 `f6d06026c93d882ee1c80ef4d7dbbba1432a77c5d87ffe5d5a62c060745ca5bb`.
- Original location: `40ce2d5a1198/nvda-source-expectation-995-successor-preparation/prepare_consumer_binding.py`, used by the retained 7acd freeze.
- Checkpoint parent: `df7591b4bd3b3b554fc59b6c91542fbac2031f88`. This is a preview source, not a final activation pin; remaining already-owned finite source intake is coordinated separately.

## Scope

The existing freezer admits only the old linear source parent. This derivative adds a separate reviewed-successor route requiring an exact source SHA, original successful source-binding proof, and its independent SHA-256. It validates the finite embedded DAG, exact old owner/source/control anchors, all current control changes and source pins, and the proof identities before invoking the unchanged existing collection and rendering checks. Omitting all successor options retains the legacy route. No admission helper or consumer template is modified.

New freeze-only arguments: `--reviewed-source`, `--successor-binding`, `--successor-binding-sha256` (all required together). The existing admission helper remains SHA-256 `c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1`; the original consumer workflow template remains SHA-256 `443a133d973c4eec679bc2da18e938c487ce926b01c07307ef3a79c6d57b9fc6`.

## Qualification boundary

Development inspection found only existing `freeze` and `main` changed, with the other 14 existing function ASTs retained. Independent review and actual positive/negative successor-freeze execution remain pending at this checkpoint. The latest preview binder stopped during historical Git worktree setup with exit 137; that is not an accepted binder pass. No old run is transferred to a current source or owner.

Actual final inputs must be freshly generated for the frozen S and its sole control child O, including the existing 330-module requested inventory, separate external inventory, exact ordinary 272/302 allocations, and focused 69-module/3566-node cohort. The canonical SOURCE_EXPECTATIONS digest is distinct from the JSON file hash. Producer IDs remain unbound until an actual successful exact-O owner run supplies the retained original wheel and receipts.

## Independent review and prepared execution

Independent source review accepted the exact derivative SHA-256 `518af1dfab307a0854321896facb9e45569a326e20aa6e8c4f267dde4f8a400b`: all 14 untouched existing functions are byte-identical; the generated proof schema and pin rules match generator `7c661c42490607b5e1ce7f069d057785aa27cbecbc97c030058382c38c022e86` at commit `fecc872d6391805cd07792fbba522be63a115478`. This is a static review, not runtime acceptance.

`qualify_successor_freezer.py` is prepared for the existing coordinated owner-binding diagnostic. It invokes the pinned derivative with genuine successful current-O binder proof, actual source collection and separate external collection, then requires six specific refusals: wrong source, wrong proof hash, changed producer, changed source pin, changed ordinary allocation, and changed finite chain. Every altered JSON file is explicitly labeled a negative mutated proof. It retains original command/stdout/stderr for every invocation and verifies the original inputs remain unchanged. The positive frozen output must preserve the exact O/S identities, independently recomputed canonical expectation digest, and unbound producer IDs. A timeout, missing output, unexpected error or wrong refusal cannot count as a pass.

Execution status at publication: NOT_RUN. The script starts no producer or consumer and changes no source. The existing remote diagnostic will supply the actual frozen source and sole three-control child. Its command requires `--freezer`, `--template-root`, `--owner-checkout`, `--owner`, `--source-inventory`, `--external-inventory`, `--reviewed-source`, `--successor-binding`, `--successor-binding-sha256`, and a fresh `--output` outside source/templates.
