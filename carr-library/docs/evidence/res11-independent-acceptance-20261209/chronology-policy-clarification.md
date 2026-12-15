# Chronology policy clarification for the converged #3668 candidate

The exact frozen policy is **e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc**. Three identical copies in the first215 primary artifact were read and independently SHA256-checked. Its `freeze_order` states: “Their labels are held from the implementing agent until prompt freeze.” It does **not** require the isolated independent author to begin drafting only after that freeze.

My earlier chronology concern must therefore be narrowed. An author BEGIN before05 does not itself disqualify an untouched cohort. The relevant question is whether any concrete new facts or labels reached the implementing agent before the actual selected prompt became immutable. No stronger drafting-start gate should be imposed.

## Recorded chronology

| Event | UTC time | Evidence scope |
|---|---|---|
| f5e0a67e8798810a0aa6c2b4637cb742dd6af307 committed | 15:44:57 | Independently read primary Git commit |
| Isolated author BEGIN | 15:48:41 | Owner's explicit published attestation in comment7557429645 |
| Actual selected prompt05a24527e66c6368f1269e797f97c03a8765038f committed | 15:50:31 | Independently read primary Git commit |
| First v4 file write | 15:52:33.497704 | Owner's explicit published attestation; I have not independently opened the source file or author transcript |
| First implementing/root and label-review reads | After that first write | Same published owner attestation; no earlier fact transfer reported |
| Any new model execution | None at the comment's publication16:06:01 | Owner's published status; public branch remained784 |

Under this reported dataflow, the actual05 prompt and f5 reporting code were immutable before facts or labels were delivered to an implementing/reviewing agent. **The reported chronology satisfies the stated isolation rule.** Drafting began before05, but inside the isolated independent author, which the original rule permits. This is eligibility reasoning from published evidence, not a claim that I personally observed the author's filesystem writes or unseen messages.

Preserve the original f5 authoring provenance exactly. Add a separate, explicit qualification binding from the unchanged v4 artifact to the selected05 behavior plus f5 reporting. That binding should identify the exact unchanged corpus/provenance hashes and distinguish authoring provenance from the final implementation being qualified. It must not pretend the author originally named05, rewrite old dates, or hide the earlier f5 freeze. No replacement cohort is required solely because BEGIN preceded05.

The next combined candidate still needs the actual published source/harness/provenance identities reviewed before first execution. Prepared orchestration8237bae was not yet resolvable through GitHub when checked; its11 no-model checks are currently an owner report, not a source/test result independently reproduced here. I have not opened any new v4 facts or labels and have initiated no model execution.

The selected remedy remains exact05 core/core tests with complementary f5 mode-aware qualification reporter/reporter tests. First215 stays23PASS/7FAIL; the policy clarification changes neither that semantic adjudication nor the accepted784 native result.
