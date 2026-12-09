# Wire4 source findings and question-level verdicts

This change addresses the original first70 output failures without changing,
replacing or relabelling them. The original campaign source remains
0aabd47d669eb08b510648dc3fe7056c9815f007. Its 70 first responses remain FAIL;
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

## State of this checkpoint

This service-only checkpoint is for independent static review. Source/test
gates and the native synthetic fixture will be updated separately before any
frozen actual campaign. No model run or quality PASS is claimed.
