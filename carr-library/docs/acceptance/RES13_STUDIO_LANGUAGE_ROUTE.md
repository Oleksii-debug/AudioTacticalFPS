# RES-13: manual Audio Studio / local generation Windows acceptance

Base source: 355d8f893db21cbb4202af4ca9ed7bdccbc32b90.
This route is an acceptance procedure, not a native execution report. Use the
exact integrated candidate SHA at execution time, not an installed older copy.

## Preparation

- Use an isolated Windows user/profile and a new empty synthetic library and
  output directory. Do not copy private voice profiles, settings or recordings.
  Do not alter the working NVDA synthesizer, add-ons or global preferences.
- With existing source dependencies only, in PowerShell from carr-library:
  set the current process PYTHONPATH to the candidate src directory, then run
  python -m pytest -q tests/ui/test_studio_control_language.py tests/ui/test_studio_generation_language.py.
  Launch the source using python -m carr_library --data-dir "C:\Resonance-RES13-test\library".
  Confirm the actual imported module path and source SHA. If dependencies or
  permissions are absent, mark NOT_RUN; do not build/install the final product.
- Keep the existing known-good NVDA configuration. For Windows UIA and MSAA
  inspect names, roles, enabled states and focus separately; record actual
  physical keystrokes and heard NVDA announcements as separate evidence.

## Keyboard and language

1. From the main window press Alt+O; choose Interface language, Ukrainian.
   Open Audio Studio via the Audio menu (or the command launcher Ctrl+Shift+P).
   Verify its title and four pages: Сценарій, Підготовка, Виробництво,
   Відтворення. Move via Tab/Shift+Tab and Ctrl+Tab where supported by the
   native notebook. Confirm every named control in these pages is reachable,
   no invisible focus trap, and accessible names agree with visible captions.
2. Enter a synthetic project title with braces and Ukrainian letters and a
   synthetic dialogue script. Check Ctrl+S/Ctrl+Shift+S only in the isolated
   directory, Esc/close and reopening. Change interface language back to
   English and reopen; the project title, script, role IDs and shortcut
   bindings must be unchanged. Check unsaved and saved window titles.
3. On Production choose Generate local audio. Walk Music, Procedural sound
   cue, Music with composition directions, each of the four engine choices,
   mood list and all effect choices. Press Escape at each chooser, fields
   dialog and WAV/manifest picker; no worker should be dispatched on cancel.
   Check focus returns to the preceding live window, separately with UIA/MSAA
   and actual NVDA speech. System-owned standard button text may follow the
   Windows locale; record it, do not claim Ukrainian coverage without evidence.
4. Type an invalid decimal and a fractional seed. Confirm the named field
   error and no generation. Enter numeric values using a decimal point; the
   directions form lists canonical preset codes (e.g. ambient, strings, Eb,
   minor, 3/4), which must not be translated in the engine request. Exercise a
   procedural short WAV only if the reviewed local runtime is already present.
   No optional model downloads, paid service or cloud voice generation.
5. On a cancellable synthetic render, verify the pause/continue button text
   and accessible name change together, cancel stays available, the status
   says cancellation was requested (not completed), and focus returns
   appropriately after completion. For actual native operation, record job
   ID, cancellation boundary, output/receipt identity and resulting status.
6. Reload playback devices and navigate the list. Record actual device IDs
   separately from display names; no device names or user segment titles
   may be translated. Check playback status and missing-device error
   independently. Record physical playback separately from digital tests.

## Evidence boundary

The current change localizes the core studio's initial control captions and
programmatic names, title, pause/continue and cancellation messages, selected
device/segment captions, and manual music/effect generation prompts and
numeric error messages. It does not complete all internal studio subdialogs,
all dynamic playback/progress/error strings or OS-owned buttons. DAISY,
synchronized EPUB and Braille require their own native acceptance routes and
independent reader/display. The full constructor, native wx, physical
keyboard, UIA/MSAA, NVDA speech and Braille were NOT_RUN in the Linux
source-fragment test environment. No installed product or final build.
