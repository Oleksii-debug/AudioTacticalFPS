# Independent review of actual HPLT 80-pair output

**The fixed HPLT family is not accepted as quality-ready translation.** The native source application path completed, but the actual text changes numbers, actions, scientific terms and contextual meanings. All 80 pairs were read against their original source and unchanged case checklist.

This is an AI linguistic review, not a human certification. It is separate from the original rows, which remain unchanged and still record unperformed semantic/fluency review. The categories below are explanatory judgments; they do not modify any source test, corpus, prompt or acceptance threshold.

| Set and direction | No material defect identified | Minor concern | Material defect |
| --- | ---: | ---: | ---: |
| frozen64/en-uk | 18 | 4 | 10 |
| frozen64/uk-en | 21 | 2 | 9 |
| holdout16/en-uk | 3 | 4 | 1 |
| holdout16/uk-en | 4 | 1 | 3 |

The frozen corpus has 19 material findings in 64 directional outputs; the separately frozen holdout has four in 16. Even without the borderline cases, unequivocal number and action changes prevent acceptance. Examples include seventeen becoming seven; mechanical spring becoming the season; damping becoming bleaching; reducing volume becoming flipping it; birds becoming construction cranes; and unfinished work becoming inaccessible or unused work.

## Every material finding

| Direction | Case | Finding |
| --- | --- | --- |
| en-uk | Q004 | The mechanical spring became the season ('Весна'), and breaking became bursting through; the contrast between part and season is lost. |
| en-uk | Q007 | Seventeen samples became seven ('семи'); the denominator is changed. |
| en-uk | Q013 | Rescheduling Monday to Thursday became a meeting moving/travelling 'from Monday through Thursday'; the old/new-day relation is not preserved. |
| en-uk | Q014 | The archive became the actor that does not verify ('архів не перевірить'), instead of an archive failing verification; the condition is malformed and changes agency. |
| en-uk | Q017 | The derivative became 'похід' (a hike/campaign); the permission applies to the wrong kind of object. |
| en-uk | Q018 | Damping became 'знебарвлення' (discoloration/bleaching), changing the scientific process. |
| en-uk | Q025 | Turning the volume down became 'Переверніть гучність' (turn/flip the volume); the reduction instruction is lost. |
| en-uk | Q027 | The explicit 'aloud' reading requirement is omitted, although quotation integrity is retained. |
| en-uk | Q029 | Flying cranes remain 'Крани' (construction machines) instead of birds, despite the flight/wetland context. |
| en-uk | Q030 | The next unfinished section became an inaccessible section ('недоступному'); the resume boundary changes. |
| uk-en | Q003 | Low weight became 'easy'; the bag's physical property is changed. |
| uk-en | Q007 | Samples that passed verification became samples that were merely tested; the result of the check is lost. |
| uk-en | Q012 | Petro's dative name Петрові became Petrov, introducing a different name rather than preserving the recipient. |
| uk-en | Q017 | 'Unchanged' reports a current state, whereas the checklist requires the original's immutability relative to the editable derivative. |
| uk-en | Q020 | 'Not proof' became 'not evidence'; that denies evidence more broadly and changes the research claim's epistemic strength. |
| uk-en | Q022 | The quoted draft label became 'draw', changing its meaning. |
| uk-en | Q024 | The identifier's value became 'Importance'; the metadata subject is changed. |
| uk-en | Q027 | The quotation's own words became 'her words', introducing a female referent and changing ownership. |
| uk-en | Q030 | The next unfinished section became an unused section; unfinished work may already have been used, so the resume boundary changes. |
| en-uk | H007 | The claim/assertion became 'претензію', suggesting a complaint/demand; the attributed intellectual claim is changed. |
| uk-en | H002 | Restoring a deleted note became returning a note; the recovery operation is changed. |
| uk-en | H005 | The required quarantine obligation became 'should', weakening the 'must remain' constraint. |
| uk-en | H008 | Retry became a numbered 'second attempt', and the unreal past condition became a simpler conditional; the attempt count and temporal force change. |

## Integrity and practical limits

All 80 literal line, JSON, source and output hashes were checked against the original primary provenance. The 61,205-byte framed output matches SHA256 `d4036cda365d4e9d090555ef4c2b0bfb43560ad4a767fea7aefa36501703a40b`. The raw primary, separate 64/16 JSONL outputs, exports and exact source/runtime identities are preserved under `original66a/`.

All 40 Ukrainian outputs are predominantly Ukrainian. That does not cure wrong Ukrainian words or omitted meanings. QX-17 and A_B-09 remain literal in both directions, and all directional two-paragraph cases retain their paragraph breaks. These intact properties do not compensate for semantic failures.

The recorded full80 application probe took about30.83 seconds and conversion about5.55 seconds on this runner. Those are actual whole-process timings, not a speed guarantee. Model defaults and production profiles were not changed; application build/install and installed-runtime acceptance remain unperformed.

The draft installed-support source is retained only as an unqualified development checkpoint. No failed-quality family should be promoted through setup or automatic fallback. The next model must use the same frozen64 and16 holdout without case-specific substitutions or answer hints.
