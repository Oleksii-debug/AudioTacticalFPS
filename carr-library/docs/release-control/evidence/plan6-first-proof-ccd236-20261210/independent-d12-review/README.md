# D12: independent supplemental review of the original first 90 proof answers

**Completed review scope: all 90 original cases and all 91 displayed claims. Supplemental required-meaning result: 80 PASS / 10 FAIL. D12 research-answer quality remains FAIL; D12 and the full product are not DONE.**

This evidence-only supplement evaluates the first outputs from source `ccd236b46335faa05647689a0dedecb7b6124e36`, [run 48492143013](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48492143013), attempt 1, using Qwen3 4B Instruct 2507 Q8_0 through the existing local runtime. It changes no product source, prompt, workflow, corpus, label, expected fact, policy, output, or previous review. There were no reviewer model calls, retries, product-code executions, or backup replays.

## The three results remain distinct

| Record | PASS / 90 | Preserved meaning |
| --- | ---: | --- |
| Original automatic campaign | 86 | Four original automatic failures; aggregate remains FAIL |
| Previously published independent review | 83 | Seven meaning failures, preserved unchanged at custody commit `71bf791b5ab0b83d728f69b97068b089f75d99bd` |
| This supplemental review after second adjudication | 80 | Reproduces all seven failures and adds three incomplete meanings explicitly required before inference |

The initial provisional 72/90 full-expected-fact observation is retained for transparency, but it is **not the final quality score or a new acceptance policy**. Seven observations concerned qualifiers that were not separate mandatory answer slots; those cases remain PASS. One optional phrase was a minor wording concern in an otherwise complete procedure; that case remains PASS. `/root` reviewed the disputed evidence and confirmed the bounded three-case supplemental result.

Expected facts remain unchanged. The review does not turn every source qualifier into a verbatim answer requirement, require a particular number of claims, or reject a correct short numeric answer. It distinguishes incomplete explicitly required meanings from incorrect facts and source attribution.

## Additional required-meaning findings

| Case | What the answer preserves | What the pre-inference required meaning also requires |
| --- | --- | --- |
| V6-09 `v6-uk-editions` | Correct 2019/9-day/keeper and 2026/14-day/keeper-plus-leader comparison | Signature confirmation: the keeper signs in 2019; both people must sign in 2026 |
| V7-01 `av7_en_relation` | Correct NO, preliminary checks met, departure slate still lowered | The 36-minute minimum and recorded 41-minute comparison used in the requested explanation |
| V7-04 `av7_en_editions` | Correct waits, edition pairing, dry/wet comparison, and additional lantern condition | The crossing bell as the origin of the waiting intervals |

These three are `INCOMPLETE_REQUIRED_MEANING`, **not wrong values, incorrect final permission decisions, or wrong citations**. They are a bounded coverage disagreement with the original 83/90 review, which is not overwritten.

The V6 obligation document has SHA256 `2155082a55ef8cab96413e11aaaad2d41852d3e824b045521466b73db63fca03`; V7 has `60f9fdf2a45849cfd5b7fbc5036fd2fc571662b80b23555ac2aed0820b264c0b`. Both documents were independently read back byte-for-byte from exact source `ccd236…`, match the hashes pinned in the original campaign's preserved evidence, and were present in that source commit before the run began. Their recorded pre-inference freezes are December 9 at 18:35 and 19:49 UTC respectively. The source commit is December 10 at 07:01:26 UTC; the run began at 07:01:36 UTC. `obligation-freeze-verification.json` records these identities.

## All ten supplemental failures

| Category | Cases |
| --- | --- |
| False abstention despite a supported negative answer | V5-06 alcohol prohibition; V7-06 reset and insufficient check interval |
| Necessary condition treated as sufficient permission | V8-08 closed guard; V9-08 diamond token |
| Missing requested method or successful prerequisite | V5-10 leaf removal then rinsing; V6-01 outgoing group fully clear; V6-06 matching tag and packet numbers |
| Additional explicit pre-inference required meaning incomplete | V6-09 signatures; V7-01 cooling comparison; V7-04 crossing-bell origin |

Per-cohort supplemental PASS counts are **10, 10, 10, 10, 8, 7, 7, 9, 9**. All four original automatic failures remain failures. Full case judgments, source IDs, visible claim text, unchanged expected facts, original hashes, initial observations, and final second-review decisions are in `claim-review.json`.

## Identity and evidence checks

The reviewer independently downloaded the nine cohort ZIPs and aggregate ZIP from the original run. All ten SHA256 hashes match the artifact API; 1,443 archive members passed CRC checks with no duplicate member names. These ten ZIPs cover this review; source-gate and native-entrypoint artifacts are outside this archive count.

The read-only verifier checked all 270 input/request/response digests, 142 original source asset hashes and exact Unicode slices, 142 title/edition label bindings and actual request labels, 90 first calls, 90 normal-stop response envelopes, nine original cohort reports against the original aggregate, and the nine frozen corpora plus policy against exact source bytes. The original campaign SHA256 is `556b91e7d7b283842d349c16659965dac33ae630398a21a2624777b360a1f38d`; unchanged policy SHA256 is `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc`.

There are 114 raw findings: 91 displayed claims and 23 findings discarded under abstention. Hidden reasoning and discarded findings receive no credit for missing displayed answers. Internal wording issues are recorded as diagnostics, not used to invent a separate hidden-prose quality gate. The original receipts report nine reopen/restoration operations without model calls; this reviewer did not replay them.

## Files and reproduction

- `claim-review.json`: all 90 case judgments with final supplemental verdicts.
- `second-adjudication.json`: resolved review differences, exact counts, and frozen-criterion identities.
- `disputed-cases.json` and `disputed-cases.md`: the fourteen-case evidence packet, including exact questions, visible claims, expected facts, source excerpts, and distinctions between required meanings and observations.
- `mechanical-intake.json`: the earlier successful identity-only intake. Its semantic PENDING marker describes that stage; the completed semantic result is in the two review files above.
- `obligation-freeze-verification.json`: byte-exact source and original-campaign binding of the V6/V7 obligations.
- `verified_artifacts.json`: original artifact IDs, URLs, filenames, byte counts and verified hashes; no expiring URLs or local machine paths.
- `review_originals.py`: independent standard-library verifier. Place the original ten ZIPs beside it under the filenames in the manifest, then run `python review_originals.py`. It reads only the ZIPs and exact immutable source URLs, and recreates an intake report and review packet. It does not execute product code or a model. Semantic judgment is not reproduced by mechanical checks.

The original ZIPs are already preserved in the parent custody tree under `carr-library/docs/evidence/proof-48492143013/`; this supplement does not duplicate or replace them. The original 83/90 reports remain at `independent-v1-v5.json` and `independent-v6-v9.json` in that directory.

## Acceptance boundary and next step

This finishes the **independent supplemental review**, not product qualification. These are exposed regression cases: `fresh_cases=0`, `production_acceptance=false`. There is no fresh holdout, human linguistic acceptance, universal entailment guarantee, CEU approval, final build/install approval, or whole-product DONE claim.

The active implementation owner can use the preserved generic failure classes to correct answer-versus-abstention decisions, necessary-versus-sufficient reasoning, and complete requested meanings. A changed implementation still needs its own deliberate source freeze, unchanged exposed regressions, and an independently authored untouched qualification cohort under the existing policy. This supplement starts no competing implementation or inference campaign.
