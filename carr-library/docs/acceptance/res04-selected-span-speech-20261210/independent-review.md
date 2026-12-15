# Independent read-only review

Reviewer: /root/audio_finish/prosody_review. Original reviewed candidate:
cb5ab9cdc20d0a24d7b4c23a39d6b33de9dd0d08 relative to accepted 73ee5d9a.
The reviewer did not edit files or repeat broad suites. One focused ordinary
handler experiment reproduced the missing-voice reset obstruction.

## Findings and accepted corrections

1. P2: after moving a saved project, an unavailable selected voice with rate=2
   could not be replaced by a volume-only voice. The chooser recommended Reset,
   but the speech-settings handler refused missing metadata before Reset opened.
   Corrected only for an existing exact saved span: metadata says unavailable,
   controls=(), all controls are disabled and the explicit Reset stays available.
   Nondefault settings still fail the capability check before controller mutation.
   Voice, language and offsets survive reset and the subsequent explicit chooser.
2. P3: a saved volume 0.9999999999999999 displayed as 100; Reset also displayed 100,
   so the precision-preserving accept path restored the old value. Explicit Reset
   now invalidates that display sentinel, yielding exactly 1.0. Without Reset,
   unchanged fields preserve their original precision; Cancel applies nothing.

The reviewer reread both narrow corrections before commit 84a6d4ce and confirmed
that both findings were resolved with no newly admitted synthesis capability.
The missing-voice replacement workflow uses the ordinary handlers and real
StudioController. A separate inert-control callback test verifies exact Reset
and precision preservation; it is not native Windows/NVDA evidence.

## Other reviewed properties

- Exact v1/v2 shapes and legacy role identities retained; v3 composes explicit
  language with native rate/pitch/volume.
- Speech editing retains selected language. Voice selection retains parameters
  and refuses a voice lacking a required nondefault control.
- Actual production request/cache fields are rate, pitch and volume from Role.
- Source, exact selected range, voice inventory, controller/draft identity and
  edit-generation guards precede accepting modal results.
- Cancel applies no settings; the native dialog is destroyed in finally.
- Actual Flite receipt distinguishes measured sound from unperformed GUI,
  NVDA and human listening requirements.

Final reviewed product corrections are contained in 84a6d4ce. Native Windows GUI
of this new dialog remains NOT_RUN at this receipt; the existing shared producer
#3844 retains its prior exact runs and failures.
