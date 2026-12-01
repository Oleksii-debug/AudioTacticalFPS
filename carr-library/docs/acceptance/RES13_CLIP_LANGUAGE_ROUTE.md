# RES-13: Native clip editor acceptance (NOT_RUN)

Source base: `355d8f893db21cbb4202af4ca9ed7bdccbc32b90`.
Related component: #304 (the nested-dialog language helper is the identical Git blob).

## Source evidence

Linux Python 3.13.5: isolated `python -m pytest -q test_clip_labels.py` — 26 passed.
Full helper blobs and test blob matched Git object hashes. The native dialog itself was reviewed
against the exact GitHub source, not executed. Base access keys ASRMDPCTLPJNF have duplicate P;
candidate ASRMDPCTLIJNF has 13 distinct keys. The Split mnemonic changes to Alt+I;
all other button mnemonics and canonical action/track IDs stay unchanged.
Known numeric messages retain bounds; unexpected diagnostics remain visible.
Full repository command: `cd carr-library && python -m pytest -q tests/ui/test_clip_labels.py`.

## Windows acceptance procedure

Use an isolated Windows user/profile and synthetic audio, not the owner's working library or NVDA settings.
Record source SHA, wxPython version, OS build, NVDA version and selected synthesizer without changing it.
Do not install or compile a final product during source qualification. Use an existing source environment.

1. Launch the desktop, select English through Options → Interface language, open Audio Studio,
   prepare a two-chapter synthetic project, and select Edit chapter clips. Use two adjacent
   WAV clips from one retained source, a separate background clip, and a second chapter.
   Verify the initial focus is Chapter; enumerate all fields via Tab and Shift+Tab.
2. Repeat in Ukrainian after changing interface language and reopening the editor. Verify
   visible captions and names for all seven numeric controls, chapter/clip choices, clip title,
   role, destination, minimum length, split, adjacent clip, crossfade, status and Close.
   The four role captions are localized; canonical sfx/ambience/music/microphone IDs and chapter
   titles must remain identical in saved project data. Use a user title containing Ґ, ť and braces.
3. Exercise Alt+A (add), Alt+S (save), Alt+R (remove), Alt+M (move), Alt+D (duration),
   Alt+P (preview), Alt+C (copy), Alt+T (cut), Alt+L (paste), Alt+I (split),
   Alt+J (join), Alt+N (consolidate), Alt+F (crossfade), in both languages.
   Reopen after each accepted action. Confirm only the requested action is dispatched and
   no audio starts merely from opening or navigating the dialog. Check unavailable actions
   on an empty chapter, and paste with/without a session clipboard.
4. Type nonnumeric text, a comma decimal, an out-of-range gain, an excessive fade, invalid
   split/crossfade and missing adjacent selection. Verify localized known messages, status focus,
   no pending request, retained inputs and ability to correct. Verify unknown service diagnostics
   remain intact. Cancel the file picker, then Escape/Close the editor; no clip should be added.
5. For each action record programmatic event, actual keyboard action, focused accessible name
   and UIA/MSAA tree separately. Listen to NVDA speech for label, selection, enabled/disabled,
   error and status; record the actual spoken words only with consent and no private data.
   After modal close verify focus returns to the Studio command, reopen and verify selection.
6. Verify retained original WAV hashes, canonical clip parameters and correct frame boundaries
   after save/reopen; repeat with a Unicode WAV/RF64 path. Stop test processes and confirm the
   original NVDA synthesizer was not changed.

UIA/MSAA, physical keyboard, NVDA speech, independent DAISY/EPUB reader and physical Braille
display are separate NOT_RUN gates. This route does not establish their qualification.
