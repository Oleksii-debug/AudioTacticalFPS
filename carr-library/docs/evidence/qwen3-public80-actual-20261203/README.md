# Actual Qwen3 public80: execution passes; linguistic qualification is rejected

The exact Windows run [47146847571](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47146847571), job144397085491, completed successfully on control `e84a91f359edb39f2d7f1590ca37fc97117eda88` and product `4d24865b49c7ad4bc7c746694cbdb40d770f00d9`. All34 complete source modules passed697 cases with zero failures/skips. The real pinned public Qwen3-8B-Q6_K model completed all80 requests through the actual configured provider, service, cache/reopen and export path. Its owned server and probe families settled, and held inputs were reverified. None of these execution facts establishes linguistic acceptance.

## Original evidence and identity

The complete original log is retained byte-for-text as `qualification.original.log`: **485838 UTF-8 bytes**, SHA-256 `a8413361cd7973dfc94c358b0298ded3b13b9b1c6b196fb64d3bc077299f1532`.

All64 frozen and16 holdout outputs are directly present in that primary log. `pairs.original.jsonl` contains each original JSON payload, with only the Actions timestamp/prefix removed and one LF separator added. It is **59746 bytes**, SHA-256 `95509a5a358f89647d64b4032c1b4583429114a6c7f6a66788b1f8515d363110`. Every ID, direction, source and reference matched the immutable corpus. All80 source/output SHA-256 pairs were independently recomputed. No translation was corrected, omitted or replaced.

The full original source/runtime provenance and final technical verdict are retained separately. The runtime is the unchanged b6000 CPU release at4762ad7316dcdec20016ab5985fb46a27902204d. The original official Q6 model at7c41481f57cb95916b40956ab2f0b139b296d974 is6725899040 bytes, SHA-256 cb042ccd76795a8830d6be6bd4165245847cc68e41797b13bd61aed4c2cfbce6. The hard non-thinking prefix and original fixed sampling are recorded without alteration.

Artifact15751809378 is491911 bytes, API SHA-25692dbff1b184079dca26183104c4def4f34a1373f028dd11d2c187d0f900879f9. This reviewer observed its metadata; the review uses the literal primary-log outputs and does not claim a downloaded/extracted archive.

## Independent review of every pair

This is an assistant linguistic review, not a blinded human study or an automatic reference-equality score. References are acceptable examples. Meaning, conditions, negation, entities, quantities, identifiers, sequence and requested language were assessed against the actual source. Fluency and minor precision issues are separated from material errors.

| Frozen group | No identified issue | Minor issue | Material error |
| --- | ---: | ---: | ---: |
| Original32 EN→UK |10|15|7|
| Original32 UK→EN |23|6|3|
| Previously reviewed8 EN→UK holdout |1|5|2|
| Previously reviewed8 UK→EN holdout |6|2|0|
| All80 |40|28|12|

These severity counts document this reviewer's judgments; they are not a newly introduced acceptance threshold. The full per-row rationale and original text hashes are in `independent-linguistic-review.json`. The16 holdout pairs were already used for HPLT and are explicitly **not a fresh Qwen3 holdout**.

Concrete material problems include:

- EN→UK Q002 replaces a castle with a tower.
- EN→UK Q004 replaces a mechanical spring with the season and corrupts the breakage statement.
- EN→UK Q007 inserts Chinese `十七` in the Ukrainian sentence. It represents17, so this is a language failure, not a false claim that the numeric value changed.
- EN→UK Q025 changes the instruction to preparing for recording before lowering volume, reversing the source's required sequence.
- EN→UK Q026 loses the assertion that the background noise was audible.
- EN→UK Q027 introduces whispering instead of the requested aloud reading.
- EN→UK Q029 corrupts both the cranes and dawn.
- EN→UK H002 replaces deletion with issuance/publication; H008 loses the successful-retry condition.
- UK→EN Q020 strengthens lack of causal proof into lack of causal evidence; Q022 leaves the ordinary quoted word `чернетка` untranslated; Q029 replaces cranes with storks.

All exact QX-17/A_B-09 identifiers remain present, and the original two-paragraph boundaries are retained. Those successes do not erase the material failures. Numerous additional Ukrainian agreement and word-form errors are preserved and reported separately.

## Decision and limits

**NOT_ACCEPTED for linguistic qualification.** Keep this exact model/profile unqualified. The independently passing adapter/installed-setup source tests remain valid source evidence; they must not be relabeled as model quality or an activated installed translator.

The original corpus,16 holdout pairs, general prompt, publisher sampling, model/runtime pins and every response remain unchanged. No rerun, case-specific substitution, prompt hint, default-provider change or application build/install was performed as part of this review.
