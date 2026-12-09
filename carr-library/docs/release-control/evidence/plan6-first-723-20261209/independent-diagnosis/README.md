# Independent diagnosis of the first wire4 regression run

**Result: the original run remains FAIL.** This is a read-only diagnosis of the first 70 responses, not a new acceptance run and not a reassessment that converts rejected responses into usable answers.

The reviewed source is `7237059b645e2a57f83e4b4b672bdef45d78bc70`, run `48407839613`, attempt 1. The original archive is pinned at commit `5af35ab59ca1e77a529c47edf2902777985282da`, under `carr-library/docs/release-control/evidence/plan6-first-723-20261209/`. Frozen answer policy SHA256 is `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc`.

The independent reviewer read every original question, selected source text and generated response in cohorts v1–v7. The accompanying standard-library reader independently recomputed counts and hashes and checked all 10 original ZIP files, their CRCs, all 1028 members, and byte equality of every extracted member. It repeated those checks after creating this derivative. No original file, product source, fixture, policy, output or acceptance status was changed. No product code, parser, provider, model, database replay or new inference was executed by this review.

## What actually reached the product

| Cohort | First calls | Automatic PASS | Protocol rejection | Saved drafts | Saved status |
|---|---:|---:|---:|---:|---|
| v1 | 10 | 4 | 6 | 4 | All abstain |
| v2 | 10 | 4 | 6 | 4 | All abstain |
| v3 | 10 | 4 | 6 | 4 | All abstain |
| v4 | 10 | 3 | 7 | 3 | All abstain |
| v5 | 10 | 4 | 5 | 5 | All abstain; one is false |
| v6 | 10 | 2 | 8 | 2 | All abstain |
| v7 | 10 | 0 | 10 | 0 | No saved draft |
| **Total** | **70** | **21** | **48** | **22** | **21 correct abstentions, 1 false abstention** |

There are **zero delivered answer or summary claims** in these 22 drafts. The 21 automatic passes are correct missing-evidence abstentions, not successful substantive answers. A raw response containing correct facts is still unusable when the frozen parser rejects it. The report deliberately assigns no replacement benchmark score to the 48 rejected responses.

All 70 calls report `finish_reason=stop`. Completion lengths range from 130 to 1198 tokens, below the unchanged 1536-token output limit. Prompt lengths range from 584 to 1461 tokens; the largest reported prompt-plus-completion total is 2659. The observed failures therefore are not output truncation. These cases contain one source in 34 cases and two sources in 36 cases; they do not establish practical 32-source model capacity.

## Structural failure is real, but it is not the whole failure

The first parser errors are:

| First error | Cases |
|---|---:|
| Nonempty joint finding does not establish a requested relation | 40 |
| A directly referenced source unit is not marked `answer` | 5 |
| A source marked `answer` is not directly used | 2 |
| A premise does not contribute through a used joint finding | 1 |

These are first errors, not mutually exhaustive lists of all inconsistent links in a response. `diagnosis.json` records additional cross-field inconsistencies without pretending to run or replace the frozen product parser.

Wire4 asks the generator to describe the same support relationship in several places: the source's `role`, the membership of `joint.basis`, and the `requirements.units` reference list. A response can place a correct answer in a nonempty joint, cite the relevant original sources, then name only source units in its requirement. The parser correctly rejects that inconsistent object. Conversely, a source finding may be called a premise but still be directly referenced. A joint may be used while its direct answer sources are not separately used. These are observed failures of the model-authored coordination graph.

The prompt's failure to state the converse requirement for every nonempty joint contributes to the contract mismatch. It does not explain all substantive errors. Adding a sentence about `J` cannot recover a missing requested person, apply an omitted reset condition, distinguish a serial number from a patent number, or infer whether a proposed experiment has actually been performed.

Nor can the host safely discard every unused joint. In v3 case 08, direct findings say only “22 strips” and “33 strips”; the joint is the only generated prose explicitly pairing both values with the requested editions. In v7 case 01, the joint contains the actual present-tense negative decision obtained from the observations and rule. Elsewhere a joint introduces a false relation. Dropping, automatically promoting or automatically relinking joints would either lose required content or turn unverified generated prose into an accepted answer. None of these transformations was performed.

## Semantic failure mechanisms visible in the originals

### 1. A requirement can be marked established without its answer being written

In v6 case 01, the question asks for two prerequisites and the staff member who gives the release signal. The generated findings and joint cover the checks. The separate requirement about the staff member points to a source but never generates that requested answer. Authentic source IDs do not substitute for answering the question.

This is the main reason to place the final finding inside the corresponding requested part. It makes the omission observable at the part itself, instead of leaving an independently declared requirement that claims coverage through an opaque reference list. It still requires semantic review: a model can write a related but nonresponsive finding.

### 2. The value is present, but it belongs to a different attribute or event

In v4 case 03, a stool count becomes a permitted occupancy limit. In v6 case 07, the year a teaching room opened becomes the year an instrument was acquired. In v7 case 02, a maintenance-receipt date becomes a founding date. In v7 case 07, a factory number becomes a patent number.

The failure is a relation/type substitution. Matching an entity and a number is insufficient. A repair must check the exact requested attribute, event, unit and permission relation. The absence of an explicit source sentence saying “the answer is not given” must not license guessing.

### 3. A missing cross-source link is invented

In v7 case 08, one source lists devices and another counts colored envelopes. No source maps devices to envelope colors. The generated joint invents that mapping and names a winner. Citation validity cannot supply a missing join. Ordering of unrelated lists is not evidence of identity correspondence.

In v6 case 08, measurements taken at reception are converted into an illumination norm for another work surface. One generated finding even assigns a numerical reading to a cited source that contains no such number. This combines a wrong relation, wrong location and wrong source attribution.

### 4. A conditional rule is quoted without being applied

In v7 case 06, the model keeps an incidental ownership sticker, omits the relevant timed observations, omits the reset rule, and restates part of a general eligibility condition. It does not apply the post-reset 16-minute interval to the required 18-minute minimum or state the current negative decision.

A usable answer must include the actual conclusion and the facts that determine it. A general rule in `finding` plus correct quotations elsewhere is not a completed answer. The short audit in the proposed successor should compare the stated conditions with the current observations before deciding whether the requested relation is established.

### 5. Causal attribution is asserted from a confounded comparison

In v7 case 03, two factors change together. Separate comparison runs are only proposed. The generated joint attributes the effect to one factor and then changes the original experimental account by saying both readings used the new condition. A proposed isolating test is not an observed result, and an observed difference does not identify the individual causal contribution when the necessary comparison is missing.

### 6. Summaries can retain numbers while losing procedural dependencies

The English v7 summary preserves both procedures, waits, repeat limit, stop rule and dependencies. The Ukrainian v7 summary does not: its sources are presented in packing-first order, and the generated joint starts packing before the prerequisite setup/check. The first finding omits the prerequisite that permits packing. Several correct intervals remain, but the resulting procedure is wrong.

The v6 summaries illustrate a milder problem: direct findings retain more detail than the shorter joint. A second synthesis can weaken concrete conditions into generic dryness, omit repeat/continuation instructions, or conflate independent purposes. The successor should display each complete generated answer part once. Its audit must not become the only place that contains an essential method, interval or stop condition.

### 7. The generated requirement list can drift away from the original request

In v6 case 09, the model writes the correct two intervals in the findings but asks itself why the later edition checks “more often”, which reverses their meaning. In v7 case 09, the only generated requirement asks about the distractor support plates rather than the requested reflector schedule and wind rule. In v7 case 04, the findings include the extra condition, but the generated checklist covers only waiting times.

A model-authored checklist is not an independent completeness oracle. The `ask` field in a successor must remain tied to the original user's relation. A semantic reviewer must compare the parts with that original question, not accept the model's decomposition as ground truth.

### 8. A supported negative answer is misclassified as missing

In v5 case 06, the source explicitly prohibits the proposed action and the model's own joint repeats the prohibition. Its requirement nevertheless says `missing`, causing a false visible abstention. “Established” must mean the original question has a supported answer, including a supported **no**. It must not mean that the positive proposition embedded in the question is true.

The converse remains necessary: absence of evidence for a positive proposition does not automatically prove a negative proposition. When the needed relation or trigger is unrecorded, abstention is appropriate.

## Recommended next candidate

Use one local generation with part-local structure:

```text
parts[]:
    ask → audit → basis → finding → verdict
```

The field names retain this order under the provider's canonical alphabetical serialization. The recommendation does not rely on Python dictionary insertion order. No claim is made that an `anyOf` grammar inherently commits the model to a semantic branch before generation; the observable issue is the required data relationship and the order in which supporting facts and the final decision are expressed.

Each part should have the exact, bounded fields and one of two coherent forms:

- **Established:** nonempty authentic original span IDs and a complete generated finding. The finding can state an affirmative or a supported negative answer.
- **Missing:** empty basis and empty finding. The audit records the specific missing relation or link. After all parts are structurally validated, any missing requested part causes host abstention.

Keep the approved local model, one call, 1536 output tokens, 4096 context, at most 33 parts, existing source limits, 24KB response bound, and the finite runtime budget. Preserve original source identities, exact spans, original raw requests/responses, approval binding, save/reopen/restore behavior and final-output provenance. Do not normalize model prose, add hidden claims, substitute source quotations for generated findings or make a second rewriting call.

The short audit is a factual check, not a request for an extended reasoning transcript. It should identify the exact requested predicate/type and relevant conditions, then distinguish the facts that establish it from any missing link. For a derived result it should record the necessary comparison or condition application. It is not proof of entailment, and it must not replace the requested conclusion in the displayed finding.

The original UI permits an arbitrary **summary focus** over selected topic evidence. It has no host-owned flag declaring that every selected excerpt must be summarized. A blanket requirement that every selected source appear in the citation union would therefore change product scope and force irrelevant material into focused summaries. Preserve complete authenticated input and original evidence retention, permit an authentic relevant subset for a focused answer/summary, and independently assess coverage of every procedure, edition, interval and condition actually requested. Include a focused-summary subset source test.

This proposal removes the role/J/unit coordination graph. It does not remove the need to establish the correct relation. A part can still contain a confident but wrong audit, an invented mapping or an incomplete procedure. Parser tests prove structure and source identity; they cannot prove those semantic claims.

## Why not select two inference stages immediately?

The first run already contains correct one-call cross-source negative reasoning and complete complex procedures, although the wire4 parser rejects them. These data do not establish that one-pass reasoning is intrinsically incapable of the task. A simpler one-call contract is therefore the better next bounded candidate.

A fixed draft-plus-verification design remains a possible later resource decision if the part-local candidate still fails the unchanged semantic gates. It would need exactly the authorized number of calls, both first outputs retained, no adaptive retry, and a verifier that sees the original question and all original evidence rather than trusting the draft's citations or claims. It would also need an explicit context/output/runtime freeze. The same model can repeat the same semantic error, and adding the draft consumes context; a second call is not an acceptance guarantee.

No second-stage call, model run or implementation change was authorized or performed as part of this diagnosis.

## Files and reproducibility

- `diagnosis.json` contains all 70 case identities, original outcomes, raw relationship observations, per-case semantic notes, source-file hashes, artifact rechecks and the derived totals.
- `case-notes.json` contains the explicit reviewer-authored notes. These observations were written after reading the exposed originals and must not become case-specific production logic or fresh-cohort material.
- `review_first723.py` recomputes the mechanical inventory and assembles the report using only standard-library file/JSON/ZIP operations. It does not score semantic correctness automatically or import product code.

To reproduce this derivative against the extracted immutable archive:

```bash
python review_first723.py --original-directory /path/to/first723 --output-directory /path/outside/first723
```

The original 48 protocol failures and one false abstention remain failures. No fresh cohort has been consumed by this review. A successor needs source/native gates, all known regressions, unchanged independent semantic review, then a separately frozen untouched fresh cohort before product acceptance.
