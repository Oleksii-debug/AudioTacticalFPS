# Independent review of all 96 original TranslateGemma outputs

**Verdict: NOT_ACCEPTED for linguistic qualification.** The actual source and native protocol completed successfully; that does not establish translation adequacy. This review covers all 48 English→Ukrainian and 48 Ukrainian→English outputs: unchanged frozen64, unchanged previous16, and fresh16 frozen before inference.

The complete per-row review, including every source, original derivative, reference and checklist, is in `independent-review.json`. References are examples, not exact-match requirements. Root independently read all 96 originals and agrees with the eight decisive changes and two structural losses below.

| Case | Direction | Finding |
|---|---|---|
| Q002 | en-uk | The source says the door was not locked. The output says it was not closed (не зачинені). A closed unlocked door is possible, so this changes the state. |
| Q016 | en-uk | The cancelled/paused job is rendered as a workplace/job position (робоче місце), not a task. This fails the cancellation/pause workflow meaning. |
| Q032 | en-uk | The blank-line paragraph boundary in the source becomes a single newline. All three workflow actions remain, but original paragraph structure is lost. |
| Q012 | uk-en | Петрові is the dative of Petro. Rendering it as Petrov changes the recipient name; this is not merely the allowed Iryna/Irina transliteration variation. |
| Q032 | uk-en | The blank-line paragraph boundary in the source becomes a single newline. All three workflow actions remain, but original paragraph structure is lost. |
| H002 | en-uk | The source says Ira had deleted the note; the output adds випадково (accidentally), which is not stated. |
| H004 | en-uk | Silently in the audio context means without sound. Непомітно means unnoticed/unnoticeably, so the recording's acoustic state is not preserved. |
| H007 | uk-en | The source says the attributed statement is not endorsed/supported. The output asserts it is not supported by evidence, adding an evidential judgment not stated in the source. |
| H008 | uk-en | The source is an unreal past conditional. The output is a real future condition (is successful ... will be removed), changing the temporal and counterfactual meaning. |
| T005 | uk-en | The source says Danylo kept Mariia's handwritten note. The output adds that she had included it inside the book; that location/action is not stated. |

Three context-dependent semantic nuances (Q006 UK→EN agency, Q031 UK→EN narrower observations/lunch wording, and H005 UK→EN modal strength) are recorded separately. They are not counted as the decisive rejection examples. Eight further wording notes and 75 adequate readings are retained without turning natural synonym, punctuation or transliteration variation into automatic failure.

All neutral identifiers were preserved, and no wrong-language output was observed. These positive findings do not erase the content changes. The fresh T005 UK→EN output adds an unstated location/action, so the new holdout also contains a substantive fidelity error.

No corpus, reference, prompt, model, sampling parameter or original output was edited after inference. No further run, model-specific postprocessing, installed activation or provider qualification follows from this review.
