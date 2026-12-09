# Source-reviewed local research decoder helper

The existing first actual research runs reject supported answers that omit the required empty `reason` field, and two Ukrainian abstentions return an English explanation. The strict parser remains unchanged. This additive helper lets the existing single research action request the exact output schema and a localized fixed abstention reason through its existing LOCAL_ONLY provider gateway.

`LocalResearchRequest` is a separate immutable subtype of `LocalPlanRequest`. The existing local-only, one-call, zero-budget restrictions still apply. Language, exact contiguous source-key tuple, request text and the complete generated schema enter the approval fingerprint. Each schema access returns fresh containers. The provider sends the pinned server's supported `response_format.type=json_schema` with `json_schema.schema`; upstream llama.cpp b6000 tools/server/utils.hpp lines626–634 handle this exact envelope. Existing generic and planner request hashes and payloads are byte-identical.

Only shape and allowed source keys are constrained. The existing parser still checks answer/abstention cross-field rules, source IDs, duplicates, prohibited prose and budgets. Exact source authority and independent claim quality remain separate. A server rejection results in one sanitized failure and an uncertain ledger receipt; no unconstrained fallback or second dispatch occurs.

## Exact source review

- providers.py SHA256 `91ecfb6a385df6cec67b622ccbd43c3d04e416447262029486aac8a2d0687827`.
- test_local_research_wire.py SHA256 `b706a820776f9dbdb91a26fdc34e25fcaefeec98f7355c350715e3219cf90be8`.
- Parent provider blob `189bdad87788ef13b6285cd0c26d5587c948fa7f` is identical at original ba8bb59d and receiving parent7ac6ecfa.
- Five focused modules:129 PASS plus4 subtests,6.84s. Five separate existing CLI cases:5 PASS,5.10s after materializing exact scripts/ci_check.py omitted by the sparse checkout. Independent reviewer ran the22-case wire module and a separate one-dispatch/uncertain-ledger/no-second-operation probe:PASS.
- Initial test expectation for raw transport error was corrected to require the existing sanitized error; production error handling was not changed. Earlier CLI failures were missing source harness before app invocation, retained as environment failures.

The executor disconnected after these checks. Both source texts were reconstructed from their recorded edits and independently verified against the exact reviewed SHA256s; restored filesystem hashes also match. No tested bytes changed during transfer.

## Integration boundary

This helper is passive until the existing owner changes build_request to LocalResearchRequest with language and source_keys. It adds no answer core or menu. Do not cancel or duplicate the already active prompt-only regression/fresh-cohort run at7ac6ecfa. If that candidate passes its existing acceptance policy, this optional helper is not a newly invented release prerequisite. If consumed, freeze the composed wire/prompt and satisfy the existing independent cohort policy before claiming actual model quality. No new model runtime, application build/install, native or whole-plan acceptance is implied.
