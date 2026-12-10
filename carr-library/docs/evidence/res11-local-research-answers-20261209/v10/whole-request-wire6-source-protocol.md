# Wire6 source candidate: one whole-request audit

State: **SOURCE IMPLEMENTED; MODEL QUALITY NOT QUALIFIED**.

This source donor is based on
`e9a42fb116d1d5de8534f0a45ffdf29d08bdf2ab`, including its accepted
receiver carry evidence. It changes the research prompt, output schema and
parser, ports the current synthetic test responses, and isolates the exact
historical wire5 parser. It makes no Plan6 completion or release decision.

## Whole original request

`ResearchInput.question` and the request builder remain byte-exact. The model
does not create replacement questions or divide the original into its own
easier questions. The wire response has exactly `audit`, `findings`, and
`schema`; the schema value is `carr-research-draft/6`.

The one hidden audit has exactly these fields:

| Field | Bound and purpose |
| --- | --- |
| `evidence` | Nonempty source-premise text, at most 240 characters |
| `request_coverage` | Exactly five strings, each at most 80 characters |
| `unresolved` | Zero to four nonempty descriptions, at most 40 characters each |

The five coverage keys are `action_method_order`,
`attributes_units_editions`, `conditions_exceptions`,
`current_state_or_relation`, and `intervals`. A coverage value may be empty
when that aspect does not apply. The complete audit text is bounded to
240 + 5 × 80 + 4 × 40 = **800 characters** by construction. The parser also
checks that total. Repeated unresolved descriptions are valid within the
same bounds; each still causes abstention.

The separate `findings` array has zero to 33 entries. Each has exactly
`basis` and `text`: one to 64 distinct authentic span IDs and a nonempty
complete visible finding of at most 1800 characters. Exact duplicated
findings are rejected after canonicalizing basis order. Source citations
retain application-owned selected-source order.

The host validates the entire envelope, including every finding and span
reference, before considering abstention. Any unresolved item produces the
existing localized host abstention without claims. Otherwise at least one
finding is required. The audit never becomes visible prose, a saved claim,
or independent evidence of answer completeness. Finding text is displayed
directly without another model response, rewrite, or host shortening.

## Generic evidence requirements

The prompt checks requested actions and order, objects, attributes, methods,
instruments, values and units, editions, conditions, exceptions, current
states, relations and intervals. Later records and resets must be applied
before a current decision. Completing a check is distinct from obtaining
its required successful result. A negative answer needs an explicit
prohibition or a rule with the actual triggering evidence.

When different causal, identity or attribute answers remain compatible
with all supplied observations, the required relation is unresolved.
Sequence and proximity do not establish it. An absence explanation does
not provide a missing requested value, name or date.

Connected procedures stay together with their actual prerequisites, steps,
comparisons, conditions and intervals in the visible findings. Hidden
coverage text supplies no answer credit. No corpus facts, case names,
expected answers, semantic keyword lists or quality labels are introduced.

## Preserved limits and authority

The service retains one approved `LOCAL_ONLY` call, 1536 output tokens,
24000 source bytes, 24000 output bytes, 32 sources, 256 consecutive exact
source spans, 384 characters per span and 64 span references per finding.
The existing 4096-token context, 600-second request and 30-second I/O limits
remain unchanged.

Input capture, original-question request construction, authentication,
fingerprint and approval checks, revalidation, cancellation, gateway use,
rendering, stored schema1 parsing, ordinary notebook save and reopen
remain unchanged. The service tail from `generate_research` through EOF
is exactly 8300 bytes from the parent. Only `research_prompt`,
`research_schema` and `_parse` differ among existing top-level definitions.
The provider and qualification script remain byte-exact, including the
provider's generic bounded schema support.

## Tests and historical isolation

The current full service module has **128 PASS**, covering malformed
responses, source/span identity, exact direct findings, absence of audit
text from rendering and saved claims, authorization, revalidation,
approval fingerprints, cancellation, save/reopen and backup/restore.
Current qualification and native smoke fixtures change only their
synthetic response envelope.

The old wire5 service is retained byte-for-byte in the non-importable
`historical_wire5_local_answers_7aa.py.txt` fixture, pinned by SHA256.
Its **42 PASS** historical tests extract only bounded literals and four
pure helpers by AST. They preserve wire5-specific malformed parts,
missing-link, text-bound and citation controls without importing its
old transport, generator or persistence paths. Current wire6 rejects
old wire5 responses. Existing historical wire4 tests remain unchanged.

Eight relevant full modules have **396 PASS, 0 remaining failures or
skips** across the recorded diagnostic runs. The initial combined run
had three failures because the isolated diagnostic copy lacked a valid
Git HEAD; the first attempted metadata confirmation retained that same
problem. Both logs are preserved. A depth-one fetch into the isolated
copy supplied a real detached HEAD, after which the full five-test
qualification module passed without changing its assertions or the
qualification script. These synthetic runs made no model calls. They
are working-copy diagnostics, not an immutable model qualification.

Source hashes, all four language/mode prompt hashes, exact file inventory,
test counts, raw logs, and the diagnostic Git context are recorded in
`whole-request-wire6-source-checks.json`. Native Windows execution and a
fresh immutable source/model campaign remain separate gates. Historical
wire5 model failures and their unchanged original artifacts retain their
original status.
