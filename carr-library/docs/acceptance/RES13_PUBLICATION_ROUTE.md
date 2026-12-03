# RES-13: synchronized reading, keyboard and localization acceptance

Status: SOURCE CONTRACT TESTED (isolated); Windows/UIA/MSAA/NVDA and independent
reader interoperability NOT_RUN. This supplements RES13_NATIVE_ROUTE.md from
PR #246; it does not replace the publication schema or Braille routes.

## Reproduction and limits

Base: 355d8f893db21cbb4202af4ca9ed7bdccbc32b90.
Test-bearing candidate: 0b76cdd4956a75a88c1cb6b07ed351ddbe865939.
Linux, Python 3.13.5, pytest 9.0.2; wxPython and Windows absent, direct GitHub
checkout unavailable (DNS). Local test used exact extracted methods of
MediaOverlayDialog (_build, _say, _chapter_index, move_interval, move_chapter,
where, _settle; plus _tr and _state after the change) and the full new
publication_labels.py. Fake wx controls, mocked session, synchronous worker
boundary, no real audio or filesystem save. Baseline used the new test
dictionary to express the expected contract. 29 failed / 9 passed before;
38 passed after. The full label and test file Git blob SHAs match repository.
The selected source fragments have matching length and FNV-1a checksums
(before 7794 / 2023274620, after 9067 / 664841688). This is not a full app run.

In an existing authorized development checkout, from carr-library:

    python -m pytest -q tests/ui/test_media_overlay_labels.py tests/ui/test_media_overlay.py

Full checkout command: NOT_RUN in this Linux sandbox.

## Windows manual route (each interface language)

Use an existing isolated Windows test profile and a disposable test library,
with approved wxPython/FFmpeg and the already qualified synthetic publication
fixtures. Record exact candidate SHA, dependency versions, fixture SHA-256,
and test NVDA version. Do not copy or modify the owner's NVDA settings,
synthesizer, recordings, voices or library. No final compilation/installation.

1. Choose English via Options / Interface language (Alt+O); open Library /
   Read synchronized EPUB or DAISY. Repeat after changing to Ukrainian and
   reopening the reader. Check title and names of all 11 fields, text,
   mapping, status and 13 buttons. Tab and Shift+Tab traverse in each
   direction; status and measured text remain read-only.
2. With no publication loaded, verify Alt+C opens the file chooser; Escape
   cancels it. Alt+R prepares the selected file. The same key must not
   start playback. Alt+P plays/resumes, Alt+A pauses, Alt+S stops and saves,
   Alt+G seeks, Alt+W reports current position, Alt+L closes. These are
   dialog mnemonics (not changes to saved main-window command IDs).
   The duplicate C and P mnemonics in the old dialog are resolved.
   Check the enabled state before loading and during each long operation.
3. During initial preparation, Tab to Cancel preparation and press Space.
   Wait for worker settlement. Verify the final status explicitly says that
   no publication is loaded and no position was saved. No success claim or
   audio playback. Retry with the same file. Repeat cancellation after a
   previously prepared publication exists; the retained document/position
   must remain coherent. Record any failure, not just the final label.
4. Use a two-chapter fixture with at least two measured intervals. On the
   first chapter and interval, invoke Previous; on the last, invoke Next.
   Expect the respective boundary status, unchanged cursor, no new audio
   output and no interruption solely because of the boundary command.
   Navigate normally between intervals and verify source text is unchanged.
   Include a publication title with Unicode, ampersand and braces.
5. Play, pause, seek and adjust playback speed/pitch. Alt+W must present
   exact numeric time, distinguish driver-reported from estimated source
   mapping, and say word timing is unavailable. Test an unavailable output
   device and a synthetic save refusal; verify the error is readable and
   no unsupported exactness or successful-save claim appears.
6. Stop and reopen the same bytes. Verify saved position and no automatic
   playback. Close via Alt+L and Escape after preparation settles; compare
   focus with the prior main-window control. Repeat with Tab/Shift+Tab and
   with the mouse absent. Compare programmatic control state, actual
   UIA/MSAA roles/names/values, actual key action and spoken NVDA output
   separately. Do not substitute a SetName assertion for NVDA speech.
7. For both EPUB and DAISY separately, run the existing
   docs/PUBLICATION_ACCEPTANCE.md routes, then open the same fixtures in an
   independently installed compatible reader. Check chapter navigation,
   pause, resume, interval alignment, and saved-position behavior where
   supported. Record reader and version; schema validation alone is not
   independent playback. Braille remains a separate Liblouis table/hash
   and tactile-display gate under RES13_NATIVE_ROUTE.md.

Record each scenario independently: locale, key/command, source and fixture
hashes, control identity, expected/observed status, UIA, MSAA, programmatic
event, physical key, actual NVDA speech, independent reader, tactile display,
PASS/FAIL/NOT_RUN. Close test processes and restore only test preferences.
