# Installed OCR languages and scripts

The normal book-import action and Import Center share one native model chooser.
Open **Recognition models** in Import Center, or select a PDF for direct import.
The dialog checks the already selected local Tesseract runtime in a background
worker. Cancelling the dialog leaves the previous import choice unchanged.

## Keyboard workflow

1. Type a model code or language name in **Filter installed languages and scripts**.
2. Tab to **Installed recognition models** and select a result with the arrow keys.
3. Activate **Add selected**. Repeat for a mixed-language document.
4. Use **Selected models in recognition order**, **Move up**, **Move down** and
   **Remove selected** to set the order. Tesseract language order can affect results.
5. Select the model profile and any orientation or automatic language review
   options. **Use settings** returns the OCR configuration to the import workflow.

All installed safe language codes and `script/Name` selectors are shown, including
models beyond English, Ukrainian and Slovak. Recognizable names are displayed
where known; other installed models retain their exact code. OSD and the legacy
equation detector are auxiliary models and cannot be selected as languages.
Filter changes never remove already selected models. At most eight recognition
models run together in one pass; the inventory can contain up to 1,024 models.
This bounds per-pass resource use without pretending that every installed model
should be loaded for every page.

## Profiles and provenance

- **Installed models** uses the existing runtime identity and checkpoint rules.
  A portable bundle is checked against its complete manifest, including nested
  script-model files and their SHA256 checksums. An invalid explicitly selected
  bundle cannot fall back to another executable or model directory.
- **Pinned tessdata_fast** uses the existing exact upstream hashes for English,
  Ukrainian and Slovak. Other models are rejected for this profile. The actual
  import verifies the model bytes again; selecting a profile is not a successful
  inference or publisher-authenticity claim.
- A system-installed Tesseract is clearly identified as a system installation.
  The ingest pipeline fingerprints its executable and each selected model and
  checks those identities again around extraction and resumable checkpoints.

The **Offline packs** tab prepares selected already downloaded official fast or
best models, installs a reviewed pack into a new directory, and explicitly binds
that verified pack to the import configuration. See [OCR_MODELS.md](OCR_MODELS.md)
for the preparation/checksum/install/use workflow. Select models already
present on the computer. OSD supplies orientation and script observations.

**Automatic language review within selected models** uses the pinned
py3langid 0.4.0 classifier after the initial OCR pass. Its output can propose a
second page pass or independent paragraph alternatives with their original
coordinates. If a language is uncertain, outside the selected models, or the
detector is unavailable, the initial candidate remains available. The detected
language and OCR text need independent source review before approval.

An externally prepared local detector directory can be selected through
`CARR_OCR_LANGUAGE_DETECTOR_DIR`. Point it to the absolute folder containing
the `py3langid` directory from the reviewed release. The program checks each
required code file and the model against the published pins before using them.
The regular OCR time, size and pixel budgets apply to automatic review.

If no OCR engine is installed, the dialog offers **Continue with available text**.
Textual content can still use the existing native extraction path; scanned pages
remain for review. A broken or changed selected runtime produces a readable
error and keeps acceptance disabled until a successful rescan.

## Presets and saved plans

**Save preset** stores a named ordered model selection, model profile and
orientation preference in the current library's `ocr-language-presets.json`.
It contains no source passages, passwords or credentials. Version 1 preferences
remain readable. Version 2 additionally retains the selected pack's private
absolute path and independently recorded manifest checksum when applicable. Writes
use the shared library writer lock, a flushed temporary file and atomic replace.
Replacing a named preset is explicit. The versioned file is bounded and validates
duplicate keys, names and model selectors; linked or malformed files are never
silently overwritten. The complete library backup includes this optional sidecar.

Existing import plans retain their captured configuration. Changing a dialog
choice or deleting a preset affects new plans only. A saved preset with missing
models produces a readable validation error instead of silently substituting
English. A malformed preset file is retained and reported; manually selecting
installed models remains possible.

## Verification

Required source tests: `tests/extract/test_ocr_languages.py`,
`tests/ui/test_ocr_language_dialog.py`, `tests/ui/test_ocr_options.py` and
`tests/ui/test_import_center.py`. Existing desktop import handler tests verify
the canonical configuration and cancellation boundary. Portable runtime tests
also cover nested script inventory integrity.

`scripts/windows_ocr_languages_smoke.py` exercises the installed native Windows
dialog, model discovery, filter/list focus, ordered mixed selection, preset
reopening and cancellation. `--require-bundled` additionally requires the sealed
English/Ukrainian/Slovak/OSD inventory and actual English OCR on a synthetic image.
It then drives the native prepare/install/use sequence in the same dialog while
checking the original portable runtime is unchanged. The installed-package gate
also runs actual pack recognition for English, Ukrainian and Slovak and the
durable import/checkpoint regression.
These tests do not establish NVDA speech behavior or multilingual OCR quality.

The CLI adapter uses the upstream documented interfaces:
[Tesseract command-line usage](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)
and [language and script data documentation](https://tesseract-ocr.github.io/tessdoc/Data-Files-in-different-versions.html).
