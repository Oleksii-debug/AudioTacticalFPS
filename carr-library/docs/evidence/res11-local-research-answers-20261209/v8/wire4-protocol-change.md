# Wire4 source findings and question-level verdicts

This change addresses the original first70 output failures without changing,
replacing or relabelling them. The original campaign source remains
0aabd47d669eb08b510648dc3fe7056c9815f007. Its original 70-case campaign remains
FAIL with 51 independently accepted cases, 17 material meaning failures and
2 protocol rejections. Every original per-case outcome and response is retained;
mechanical provenance is separate from semantic acceptance.

The model first fills one exact application-keyed evidence group for every
selected source. A source finding is generated prose, not an authenticated
quotation. Its basis uses only that source's original opaque span IDs. Source
roles distinguish directly answering facts, premises for a joint conclusion,
and irrelevant sources. A role is not a whole-question sufficiency decision.

After all source findings, the model may state one joint conclusion and then
a compact checklist of the original requested relations. The application
derives the result from established/missing verdicts. Any missing relation
produces a localized abstention with no answer claims. There is no model
status/reason field to contradict the verdicts.

For an answer, every answer-role source must be used directly, every premise
must contribute through a used joint conclusion, and irrelevant sources cannot
support established requirements. The application publishes each used source
finding unchanged, in selected-source order, and the optional joint text last.
Joint citations also use selected-source order. No second rewrite, fallback,
model call, retry, or post-hoc source-text substitution occurs.

The wire schema is carr-research-draft/4. Stored ordinary drafts retain
carr-research-draft/1 and the existing notebook, citation and backup contracts.
The request's source snapshot, provider, approval, ledger and qualifier remain
unchanged. The exact new prompt/schema still enter the one-call approval hash.

## Explicit resource change

MAX_CLAIMS changes from 8 to 33: at most 32 selected-source findings plus one
joint conclusion. The requested-relation checklist also has at most 33 items.
Each generated finding or joint text remains at most 1800 characters.
Selected sources remain capped at 32, source bytes at 24000, parsed output
bytes at 24000, spans at 256, and per-source finding basis at 64 exact spans.
The provider remains one local call, 1536 output tokens, zero remote spend;
the executed context/time bounds remain 4096 tokens and 600 seconds.
The provider code and these latter resource controls are not changed here.

This documented resource adjustment is not a quality-policy change. It does
not guarantee that any bounded model response is correct or complete. Source
membership and unit coverage cannot prove semantic entailment; independent
review of all actual claims and the unchanged acceptance policy remain required.

## Prepared source and test donor

The service, affected unit/qualification tests and synthetic native fixture are
prepared for independent static review and subsequent source gates. The original
authority, cancellation, save/reopen and backup tests remain. New inert checks
cover all selected source groups, own-source spans, role/J/requirement failures,
host-derived abstention, an explicit cross-source negative versus a missing
trigger, exact direct projection, 32 source groups plus J, 33-claim storage,
256 spans within the 64 KiB schema budget, field order and the unchanged UTF-8
output bound. These are structural tests, not actual model-quality evidence.

The old campaign-v7 test harness is explicitly pinned to exact original wire3
service bytes from 0aabd47d669eb08b510648dc3fe7056c9815f007, SHA-256
09297b723f857997b268520eaa8243c3d91c3cf63da1bd05cb140b024bec2096.
Only its pure prompt/schema/span/request builders are extracted inside those
historical tests. No archived generator/parser is called, no old campaign,
policy or auditor is rewritten, and no production compatibility fallback is
introduced. The existing provider and snapshot dataclasses remain unchanged.

This donor has not been executed in the unavailable local executor. Source
tests, native synthetic verification and independent actual semantic review
must report their own outcomes. No test PASS, model run or quality PASS is
claimed by this authoring checkpoint.
