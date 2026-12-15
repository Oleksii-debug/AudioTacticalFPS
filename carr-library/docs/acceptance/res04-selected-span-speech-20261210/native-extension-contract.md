# Selected-span speech controls: native extension for the existing RES-04 producer

Candidate: 84a6d4ce2f8cce29de8108eab9bc22b239910873.
Source tree: e23c7b76278d672d06cf26a1f6252fc7d43a7726.
Base: 73ee5d9afdf0ede0a9edee54b412f4e98b298ac5 (accepted language #3854).
Run only after preserving the current #3844 verdict. Compose its current owner changes;
do not replace its key-edge, CRLF, exact source, timeout, cleanup, source-hash or language assertions.
This adds a new material UI scope; it is not evidence that the earlier package contains the feature.

## Existing ordinary flow to extend

After assigning the real installed SAPI voice and its reviewed language to the exact
native selection, retain the current record, defaults, source, editor state and saved bytes.
Use the actual named button in the Script page to open the added modal through the
producer's owned native keyboard helpers. Do not substitute controller, inventory or modal.

| Item | EN name | UK name |
|---|---|---|
| Script button | Speech settings for selected text... | Параметри мовлення виділеного тексту... |
| Modal title and name | Speech settings for selected text | Параметри мовлення виділеного тексту |
| Rate, native SpinCtrl | Speech rate from -10 to 10 | Швидкість мовлення від -10 до 10 |
| Pitch, native SpinCtrl | Speech pitch from -10 to 10 | Висота мовлення від -10 до 10 |
| Volume, native TextCtrl | Speech volume from 0 to 100 percent | Гучність мовлення від 0 до 100 відсотків |
| Readable capabilities | Selected text and voice capabilities | Виділений текст і можливості голосу |
| Apply | Apply speech settings | Застосувати параметри мовлення |
| Reset | Reset speech settings | Скинути параметри мовлення |
| Cancel | Cancel | Скасувати |

## Assertions for EN and UK

1. Exactly one real modal and one named field of each kind; rate/volume enabled for
   the actual SAPI inventory, pitch visible and disabled. Read-only context includes
   the exact selected text preview, actual voice name and localized unavailable explanation.
   Do not claim positive native pitch synthesis from SAPI: that adapter has no pitch control.
2. Change rate and volume with owned injected keys, then Escape. Neither span record,
   defaults, immutable source, draft edits nor saved bytes changes.
3. Reopen, enter rate=2 and volume=50, leave disabled pitch=0, apply through the real
   named button. Source-bound start/end and immutable source remain exact; saved voice
   and explicitly selected language remain unchanged. The selected span is (2,0,0.5),
   the selected production role has the same settings, and unaffected roles keep defaults.
4. Ordinary managed Save writes outer Studio version 5 and nested span version 3.
   Every span row has language/rate/pitch/volume. The manager's real row displays the
   saved language plus localized rate, pitch and volume. Cancellation preserves it.
5. A fresh process opens the same saved project through the existing ordinary reopen
   route. Its source, span, language and plan settings equal the saved candidate. Open
   the modal and verify native field values (2,0,50), including disabled pitch.
6. Reset speech settings changes the visible fields to (0,0,100) but not the project
   until Apply. Test Reset+Cancel preserves (2,0,0.5), then Reset+Apply keeps the exact
   voice/language and changes only the three controls. Ordinary Save returns the nested
   document to version 2 for an explicit language or version 1 for inherited language.
   Existing assignment removal and independent close/resource/executor assertions remain.
7. Retain all original source/module/harness identities, native input receipts and
   process IDs. Add field capability/value receipts and saved payload hashes.
   Physical keyboard, NVDA speech and human acoustic approval remain NOT_RUN unless
   separately performed by the proper existing human acceptance route.

## Already observed local evidence; not a native GUI substitute

- 6 complete source modules: 444 PASS and 38 separately counted subtests.
- Studio -> registry -> actual renderer fixture: language+rate+pitch+volume forwarded;
  only changed selected speech request generated; reset reuses the original output.
- Actual installed Flite through ordinary Studio save/open/render and actual FFmpeg:
  selected volume 50 percent RMS ratio 0.499999785, equal 241200 frames at 48000 Hz/stereo,
  older master byte-identical, repeated output identical. Flite's real adapter rejects
  nondefault rate/pitch with EngineUnavailable and creates no substitute output.
- These are authored public fixtures; no reference voice/model is downloaded or cloned.
