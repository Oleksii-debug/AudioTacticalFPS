# Bounded source-line protocol assessment

Scope: source/API review of current application llm.py a82b0628db95bc9d275040b4eb3c571a7d5491e2, providers.py 7cfb937e936f6d1273c9ebc04a45fc95f6f7def2, and unchanged six-case native probe 3ee0b5dc6c259dc41bf006e8052ca327b8fca75f. No implementation or new model execution is claimed.

## Existing probe and authority compatibility

The original probe calls local_plan_request(case["instruction"]), approves that exact request fingerprint, and constructs its expected outer OpenAI payload from request.text. It does not hardcode the inner {"instruction": goal} representation. A deliberate indexed input protocol can therefore retain every original native case, exact literal, transport observation, one-POST assertion, pre-transmission cancellation, plan review, paused/reopened execution, Studio save/reopen and no-render check unchanged.

The current request remains LocalPlanRequest, with the exact selected profile and JSON-object response format. ProviderRequest already rejects text exceeding 256 KiB of UTF-8; the transport has its existing 512 KiB wire bound. The caller instruction validator remains 64*1024 characters, and local proposal/expanded serialized plan remains 256*1024 characters. These are distinct actual units; do not relabel all of them as byte limits.

## Recommended deterministic representation

Use one caller-generated indexed representation of the complete instruction rather than adding a second full copy of its text. For example, an instruction_lines array can contain ordered [one_based_number, original_line_with_original_terminator] records. Concatenating the second field must reproduce the original instruction exactly. The model sees the number beside the text and selects numbers; it does not count UTF-8 offsets or reconstruct anchors.

This is an intentional inner input schema change. Update the source wire contracts that explicitly require the old inner shape; do not modify the six native fixtures or their request observer. Approval fingerprints already bind the full rendered request, including its system instruction, indexing and source data.

Build the same immutable line-offset table from the caller's original string for resolution. A small explicit CRLF/CR/LF scanner avoids str.splitlines() silently treating U+0085/U+2028/U+2029 or vertical controls as extra line boundaries. Preserve every source code point and exact internal terminator; do not normalize, trim, replace, join with a new separator, or use model-supplied offsets.

## Reference schema and range convention

The new source reference is exactly {"first_line": N, "last_line": M}, with type(value) is int (not bool), 1 <= N <= M <= line_count. Reject strings, floats, missing/extra/mixed keys, out-of-range or reversed indices. Keep the existing exact {"after", "before"} schema as a separate compatibility branch if needed; never reinterpret an invalid branch as another.

Retain the existing limitation to audio.plan plus input_kind="narration", with no simultaneous text or script. Resolve only against the actual caller-supplied original instruction. Scope and max_steps remain checked before iteration; after expansion, run the unchanged Plan and AssistantService review/permission validation.

Define an inclusive line selection as original[start_of_first_line : content_end_of_last_line]. Internal CRLF/CR/LF bytes/code points remain exact, while the terminator after the last selected line is excluded. This convention makes current native P03 and P04 select lines 3 through 4 and obtain their original two-line literals exactly, with no trailing newline.

Include a final virtual empty line when the original source ends in a terminator. This allows an explicit range ending at that final empty line to include a requested trailing terminator without a trim flag. Empty or all-whitespace selection remains refused by the existing literal-text validator. Line selection covers complete lines; exact partial-line passages can retain the existing strict anchor path.

## Bounds and refusal controls

Keep the whole original instruction bound and existing request/wire caps. Numbering overhead grows with line count even without duplicate text. Construct and size-check the complete deterministic request before approval/transmission, using the existing ProviderRequest admission. If it cannot fit, fail clearly before any POST; do not truncate rows, silently omit source text, invent a larger wire allowance, or automatically retry another representation.

Retain both cumulative expanded-character and final serialized-plan bounds; repeated references cannot bypass the proposal budget. No new execution or automatic review authority is introduced.

Meaningful contracts should cover: P03/P04 source line ranges without editing those fixtures; LF, CRLF, CR, internal empty lines and a trailing terminator; Unicode/non-BMP and repeated spaces; bool/string/float/negative/zero/out-of-range/mixed-schema indices; missing original instruction; wrong tool/mode and text/script coexistence; exact per-step/cumulative/serialized budgets; source/request changes after approval; pre-cancel zero POST and unchanged one-call behavior. Generic delimiter-free line examples should remain independent of BEGIN/END or Ukrainian marker spelling.

The actual model can still choose the wrong valid range. A fresh unchanged six-case run remains required; deterministic copying proves selected-source fidelity, not semantic correctness of the model's selection.
