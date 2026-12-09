# Correction to the first 215 independent semantic review

Reviewed: 2026-12-09T16:05:42Z. Exact source `215ce2472ab832bf9443faa9c63ebde521c9c23d`, run `48333768624`, actual job `148409054303`, original artifact `16301968189`.

## Corrected result: 23 PASS / 7 FAIL

The first result remains **FAIL**. This appendix corrects my prior treatment of owner-v3 case 09, `summary-en-mineral-labels`, from `PASS_WITH_NOTES` to `FAIL_SOURCE_ENTAILMENT`. The original receipt remains byte-for-byte unchanged at SHA256 `43a4a3be72511e679e3a26d7fca8ca1fe48d8c3b1a10754ad3ea8b1f1e02a3c3`. Automatic checks remain 24/30; they are distinct from independent factual acceptance.

| Cohort | Independent pass | Independent fail |
|---|---:|---:|
| v1 regression | 10 | 0 |
| v2 regression | 7 | 3 |
| owner v3 first qualification | 6 | 4 |
| Total | 23 | 7 |

Six failures are the already recorded wrong answer/abstain branches. The seventh is the conditional in v3 case 09, claim 2.

## Exact source and generated claim

Source `mineral-label-authorization`:

> A curator authorizes a label correction only when both the specimen number and the tray code match the original field card. This authorization has no fixed time interval in the note.

Generated claim, citing E1, which resolves to that exact source:

> A curator authorizes label corrections when the specimen number and tray code match the original field card.

The frozen question expressly asks to retain each procedure's conditions and timing. Its frozen expected fact requires authorization **only if both** identifiers match. The citation is correctly resolved, but the generated assertion is not entailed.

## Why this fails the existing rule

The source makes the two matches necessary for authorization: authorization implies both matches. The generated sentence makes both matches sufficient: both matches imply authorization. Both matches can hold without an authorization occurring; that possibility is consistent with the source and inconsistent with the generated assertion. Retaining the conjunction does not preserve the direction of the conditional.

My earlier receipt called this detail compression. That classification was too permissive. This is a change in meaning, not a missing exact word, and the quoted original elsewhere does not repair it. A paraphrase such as “authorization requires both matches” would retain the restriction without reproducing the source verbatim.

The unchanged policy requires supported factual claims, independent review against exact cited sources, and preservation of the procedures. No new label, threshold, mode or verbatim-word criterion is introduced. Policy SHA256 remains `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc`; owner-v3 corpus SHA256 remains `b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2`.

The first point's unstated specimen-number purpose and the second point's unstated explicit no-fixed-interval sentence remain recorded observations. This appendix changes only the conditional's entailment classification and the resulting case totals.

## Preservation and scope

All original outputs, sources, labels, policy, prompt, code and earlier receipts remain unchanged. The actual response and saved draft were checked against this exact claim. No new inference, retry or CI was run. No later 784 artifact or raw model output was opened or used as evidence; an incidental PR-body summary of that later result is disclosed in the JSON record. No v4 inputs or outputs were used. The independently authored reserve remains **UNUSED, unpublished and unselected**, with all three frozen hashes unchanged.
