# RES-13: Native accessibility acceptance (NOT_RUN)

Base source: 355d8f893db21cbb4202af4ca9ed7bdccbc32b90.
Use the candidate SHA and exact dependency inventory at execution time; do not
inherit an earlier installed-build result. This is a manual route, not evidence
that Windows, UIA/MSAA, NVDA, external readers or a Braille display passed.
Do not build or install the final product merely to execute this route.

## Isolation and evidence

Use an existing approved Windows test environment, a disposable library and a
separate test user/profile. Do not edit or copy the owner's NVDA configuration,
active synthesizer, private voice references, library paths or recordings.
Record only the test environment's versions, source SHA, synthetic fixture
hashes, command IDs, actual observed names/values/events and sanitized results.
If a test cannot be performed, record NOT_RUN and the missing dependency.
Do not silently replace the selected synthesizer. Close test processes.

## Source and programmatic native tests

From carr-library with its existing dependencies:

    python -m pytest -q tests/ui/test_progress_labels.py tests/ui/test_progress_presenter.py tests/ui/test_operation_progress.py tests/ui/test_shared_progress.py
    python scripts/windows_progress_smoke.py --native

The smoke script's Linux exit 77 is NOT_RUN. Even a Windows PASS does not
establish physical keyboard operation or actual NVDA speech.

## Physical keyboard and screen reader (each language)

1. Start the application with a synthetic test library. Record the focused
   control, accessible name and the main-window title. Open Options with Alt+O;
   select Interface language, Ukrainian. Press Alt+O again. Traverse every
   top-level menu using Alt and arrow keys, then Escape. Repeat in English.
   Verify the same command IDs and existing accelerators; include PR223 and
   PR234 in the integration candidate when checking their fixes.
2. In Options / Keyboard shortcuts, assign an unused shortcut, cancel one
   change, save another, reopen the dialog and reopen the same data folder.
   Search for its English caption, Ukrainian caption and shortcut. Verify
   the saved ID and assignment, then restore the synthetic profile's defaults.
3. Open Help / Progress feedback settings. Traverse with Tab and Shift+Tab,
   including mode, interval, volume, four checkboxes, voice selection and
   confirmation/cancellation. Use Ukrainian decimal comma and dot in numeric
   fields; reject malformed or out-of-range values. Cancel must preserve the
   prior settings. Confirm a valid change, reopen and check saved values.
   Verify accessible names separately from labels; the UI language must not
   select a different speech voice or change its explicitly chosen language.
4. Run the existing progress smoke route with measured 0/25/50/75/99/100 and
   unknown totals; verify a long synthetic import in the desktop. Use Ctrl+Alt+P
   or its saved assignment, return to the prior control, and cancel via the
   named main-window button. Distinguish request, acknowledged cancellation,
   failure and verified completion. Do not mark 100 before durable success.
   With the operation active, test focus retention and the progress query.
5. Simulate notification-output failure using only a disposable test
   configuration. Status must retain a current error when work advances and
   remove it after notification recovery. Switch interface language on an
   unchanged event when the existing UI permits it; verify labels and status.
   Native status events, UIA/MSAA values, physical key actions, and NVDA speech
   are four separate evidence columns. A label setter is not an NVDA result.
6. Repeat with progress audio Off, then opt-in Beep/Speech only if a compatible
   test-local voice is installed. Check NVDA progress output separately,
   including background behavior and no double announcement, and ensure no
   progress cue enters a test recording or rendered PCM. Do not change the
   user's working NVDA synthesizer. Restore test preferences.

## Publications and Braille

Use docs/PUBLICATION_ACCEPTANCE.md and its pinned validator routes:

    python scripts/epubcheck_acceptance.py --archive C:\test\epubcheck-5.3.0.zip --java C:\test\java.exe --report C:\test\epubcheck-report.json
    python scripts/daisy_schema_acceptance.py --schemas C:\test\pinned-dtds --report C:\test\daisy-dtd-report.json

Paths are examples for existing verified tools, not installed locations.
Independently open the generated multi-chapter EPUB and DAISY in an external
reader, not just the internal synchronized reader: navigate chapters and
intervals, pause/resume, seek, reopen and compare text/audio alignment with the
known fixture. Record each reader/version and each format separately.
In Resonance, Library / Read synchronized EPUB or DAISY, use the same fixture:
test keyboard navigation, stopped/cancelled load, focus return and saved
position. No external reader interoperability is certified by schema checks.

For Braille export, use Documents or Tools / Export UTF-8 text to Braille
(the existing installer reuses either menu, or creates Documents). Use a synthetic English
and Ukrainian text containing punctuation and numbers. Record exact Liblouis
version/table hash, chosen table, output format and compare with an independent
reference. Test on an available Braille display with the isolated NVDA profile;
record actual navigation and tactile review separately. No display = NOT_RUN.

## Evidence template

For every route record: source SHA, runtime/build identity, fixture hash,
language, exact key or command, expected and actual result, UIA, MSAA,
programmatic event, physical keyboard, NVDA speech, independent reader or
Braille display (when applicable), PASS/FAIL/NOT_RUN, and remaining action.
