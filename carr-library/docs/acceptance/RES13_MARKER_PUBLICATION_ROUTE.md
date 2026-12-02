# RES-13: scene markers and synchronized audiobook metadata acceptance

Procedure only; no native Windows run has been performed for this candidate.
Base: 355d8f893db21cbb4202af4ca9ed7bdccbc32b90. Record the exact integrated
SHA, imported source path, Python, wxPython, Windows and NVDA versions at run time.

## Preconditions

Use a separate Windows profile, an isolated synthetic library, and a new
output directory. No personal recordings, voice profiles, private library,
NVDA settings, external inference or final installer. Do not change the
existing NVDA synthesizer or add-ons. Use already available dependencies only.

From the candidate's carr-library directory, set the current PowerShell
process PYTHONPATH to the candidate src directory and run:
`python -m pytest -q tests/ui/test_res13_marker_publication.py`.
Launch existing source with
`python -m carr_library --data-dir "C:\Resonance-RES13-test\library"`.
If unavailable, record NOT_RUN and the missing dependency.

## Scene markers: English and Ukrainian

1. In the main window press Alt+O; choose Interface language, then Ukrainian.
   Open Audio Studio using its Audio menu or the command launcher (Ctrl+Shift+P
   when assigned). Open an independent Structured production script with two
   synthetic scenes. In Production choose Edit scene markers.
2. On open the scene choice must receive focus. Tab and Shift+Tab through
   scene, existing marker, name, position, status and all four buttons.
   Record UIA/MSAA name, role, enabled state and focus separately from
   physical key events and actual NVDA speech.
3. Enter a name such as "Мітка {A}&" and a position of 0.00003 seconds with
   a 48000 Hz project. Alt+A requests add, Alt+S saves selected settings,
   Alt+R requests removal. These mnemonics must match the English route.
   Check the returned position is 1/48000 seconds and the name is unchanged.
   Confirm that the dialog returns one action, never publishes or renders.
4. Save the project with Ctrl+S; reopen and select the marker. Confirm the
   name, identity and position survive. Check the marker is selected even if
   it belongs to the second scene. Change scene and check unavailable edit
   and remove are disabled. Type abc, nan, -1, an empty name and a multiline
   name; the dialog must remain open and move focus to its localized status.
   Escape or Close must leave the saved marker unchanged.
5. Return to the main window; choose English and reopen the same project.
   Repeat the focus and mnemonics, verify English captions while the source
   name and scene identity remain byte-for-byte unchanged.

## Synchronized EPUB and DAISY metadata

1. For a synthetic completed local render (no new model downloads), choose
   Export synchronized EPUB and, separately, Export DAISY 2.02 in Production.
   The metadata dialog opens before the destination picker. In Ukrainian,
   verify title, labels, accessible names, initial focus on publication
   language, status and explicit Підтвердити / Скасувати captions. With
   English selected repeat the same route. Alt+O and Alt+C in this dialog
   are the requested local mnemonic contract; physical behavior is NOT_RUN.
2. Use sk-SK as publication language while interface is Ukrainian; author
   "Author {1} & Автор" and publisher "Vydavateľstvo" must be retained exactly.
   EPUB hides publisher. DAISY requires publisher and its narrower language
   syntax. Test not a tag for EPUB and zh-Hant or empty publisher for DAISY.
   Invalid values focus the status, produce no request and do not open the
   destination picker. Escape and Cancel must produce no export.
3. On success choose a new output file. Verify destination overwrite is
   rejected by the existing publication service. Save, reopen and inspect
   the actual package in an independent EPUB media-overlay reader and
   DAISY 2.02 reader. Check sync boundaries, untranscribed gaps, navigation,
   source and metadata. Compare actual file hashes and publication receipts.
4. Unicode Braille export and a physical Braille display are separate
   acceptance routes; this metadata patch does not change Braille.

## Evidence separation

The Linux isolated callback regression uses fake wx controls, exact source
files and extracted validators; it is not native wx, UIA/MSAA, physical
keyboard, NVDA speech, independent reader, actual export or Braille evidence.
Record each of those dimensions separately as PASS/FAIL/NOT_RUN with the
actual test route and artifact. No final packaging or installation.
