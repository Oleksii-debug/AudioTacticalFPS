# OCR languages and verified offline model packs

The Library menu includes **OCR language models: Fast and Best**. It opens a
native, keyboard-operable catalogue of the two reviewed official Tesseract model
families. Search by a language name or model identifier, check one or more rows
with Space, choose the local folder containing those model files, and choose
**Install selected**. Filtering does not discard checked rows; the selection
summary includes all checked models in the current profile. Fast and Best keep
separate selections and installed files.

The catalogue contains **163 Fast entries** and **162 Best entries**. Entries
include language models, script models, orientation/equation auxiliaries and a
materialized compatibility alias. These counts are not a count of human
languages, supported voices or qualified dordiai-voices entries. The separate
135-entry voice qualification requirement remains independent.

## Choose recognition models when importing

Importing PDF documents opens an OCR selection dialog. Choose the models
installed with the OCR runtime, Managed Fast, or Managed Best. Select only the
languages or scripts the document needs. English is the initial selection when
available; the application does not load every installed model by default.
Add text models to the ordered selection and use Move up or Move down to set
recognition priority. Up to eight text models enable an explicit mixed-language
Tesseract pass. Switching model sources reloads their inventory before accepting
the settings; an inventory from a different profile is refused.
An installed `osd` model enables the separate optional orientation control.

`script/Latin` and `script/Cyrillic` are distinct from language models such as
`lat`, `eng`, `ukr` and `slk`. The exact model identifier and byte identity remain
in extraction and resume provenance. Script selection and orientation detection
are **not automatic language identification**. The separate opt-in
**Automatic language review within selected models** performs bounded offline
first-pass language analysis and paragraph OCR through the same selected runtime.
Its detector confidence is not a per-language OCR accuracy benchmark; see
[AUTOMATIC_OCR.md](AUTOMATIC_OCR.md) for the retained evidence and limits.
OCR remains an unverified candidate until the existing independent
source-review workflow is completed.

### Existing selections and presets

The ordered language chooser, built-in choices and named library presets remain
available. Existing version-1 presets keep the bundled/system model binding.
Version-2 presets retain their exact reviewed-pack path and independently recorded
manifest checksum. These files are read without a migration write. Saving a
Managed Fast or Managed Best choice writes version 3 and retains earlier preset
rows in that same file. Resource limits belong to the import configuration and
are preserved when a language preset is applied.

The Offline packs page opens the same Fast/Best manager as the Library menu.
It also accepts an existing reviewed pack with its original manifest checksum;
activation verifies that pack before replacing the current choice. A reviewed
pack cannot be combined with a managed profile. Missing or changed bindings fail
explicitly. A restored preset retains its original binding and never guesses a
replacement folder or silently activates another model family.

## Prepare a local model folder

This manager performs **no network requests or automatic downloads**. Acquire
the desired official model files separately, with the same filenames and source
revision shown in the model details. A source folder can contain, for example:

```text
eng.traineddata
ukr.traineddata
slk.traineddata
osd.traineddata
script/Latin.traineddata
script/Cyrillic.traineddata
```

The folder is read without modification. The manager accepts selected files
only if their size and Git blob digest match the pinned upstream source tree.
It records SHA256 over the copied bytes and keeps the full upstream Apache-2.0
notice. The Fast `frk` compatibility alias is materialized from the exact
`deu_latf.traineddata` bytes; no filesystem symlink is installed. An archive,
symlink, reparse point, network share or arbitrary executable is not a model
source. A model from another revision or model family is refused rather than
silently substituted.

The reviewed sources are:

- Fast: [tessdata_fast at 87416418657359cb625c412a48b6e1d6d41c29bd](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd).
- Best: [tessdata_best at e12c65a915945e4c28e237a9b52bc4a8f39a0cec](https://github.com/tesseract-ocr/tessdata_best/tree/e12c65a915945e4c28e237a9b52bc4a8f39a0cec).
- [Official model-family documentation](https://tesseract-ocr.github.io/tessdoc/Data-Files.html) describes Fast as the speed-oriented integer models and Best as the larger floating-point family. Actual accuracy and speed depend on the source and hardware. Both use the LSTM engine; orientation uses its separate legacy OSD mode.

The complete Fast selection occupies **706,776,225 model bytes** including its
physical compatibility-alias copy. Best occupies **1,774,547,803 model bytes**.
The UI displays exact selected sizes, including previously installed models.
Installation checks free space and streams each file instead of loading a full
pack into memory. Complete packs are optional; a small selected set is sufficient.

## Integrity, cancellation and recovery

Installation activates the complete selected batch only after every selected
file passes verification. Cancel leaves the prior manifest active. Validated
but unregistered copies left by interruption can be reused by an explicit
retry. Existing altered files are reported, never silently overwritten.
Recognized interrupted link publications are recovered only after verifying
their exact bytes and accounting for their staging link; unrelated links are
rejected. Model and license writes are staged, synchronized and activated
atomically. Concurrent changes to the starting manifest abort activation.

Installed-status labels are a manifest inventory. Before recognition, selected
model bytes and the license are verified again. The engine executable and any
portable runtime manifest are checked independently. The same selected model
identity is checked after recognition and included in resume identity, so a
changed model cannot silently continue an existing extraction job.

These checks establish correspondence to reviewed upstream bytes and local
integrity. They are not publisher signatures, a hostile-OS sandbox or proof of
OCR accuracy. Model packs are optional local resources; retain the original
offline model folder if you want to reinstall without network access. Research
sources, notes and evidence remain separate from model-installation storage.

## Command-line use

The same catalogue and installation boundary are available without starting the
desktop or opening a research database:

```powershell
research-library --list-ocr-models --ocr-profile fast --ocr-model-search Ukrainian
research-library --list-ocr-models --ocr-profile best --ocr-model-search "Latin script"
research-library --install-ocr-models C:\Offline\tessdata_fast --ocr-profile fast --ocr-model eng --ocr-model ukr --ocr-model slk --ocr-model osd
research-library --verify-ocr-models eng+ukr+slk --ocr-profile fast
```

`--ocr-all-models` explicitly selects the entire chosen family for installation
from the supplied local folder. `--ocr-model-store` selects a separate absolute
local store for that command; the native application uses its standard local
model store unless an explicit `CARR_OCR_MODELS_DIR` override is configured.
No CLI operation implicitly acquires missing models.

## Implementation and acceptance boundary

The shared identifier validator accepts a root model identifier or exactly
`script/<identifier>` while rejecting traversal, drive names and arbitrary
paths. Existing pinned English/Ukrainian/Slovak policy remains available.
`Config.model_profile` defaults to `installed`, preserving prior callers;
`fast` and `best` select managed packs. The Fast pinned policy cannot be combined
with the Best family. Package data includes both complete upstream notices and
the versioned catalogue. Model-pack installation itself adds no Python dependency.
The separate opt-in automatic language review uses the reviewed py3langid and
NumPy closure described in [AUTOMATIC_OCR.md](AUTOMATIC_OCR.md).

Tests cover exact source identity, real local OCR, aliases, mixed selection,
portable script discovery, tampering, bounded copying, disk exhaustion,
cancellation, interrupted installation, manifest changes, native control routing
and CLI behavior. The native smoke script exercises actual wx controls when run
on Windows. Automated GUI tests do not establish manual NVDA acceptance; that
status must be reported from an actual Windows/NVDA session.
# Integrated selector and reviewed-pack compatibility

The application uses one ordered language selector for direct PDF import and
Import Center. `ocr_selection.choose_model_config` is a compatibility entry
point to `ocr_language_dialog`; it does not open a second profile/language
wizard. The selector offers installed models, the retained pinned Fast policy,
managed Fast or Best profiles, and the existing independently verified external
pack workflow. Its **Manage official Fast and Best models...** action opens the shared
offline installer. The Library menu opens that same installer.

Installed inventory comes from `ocr_languages.discover_languages`. The older
`discover_installed_models` interface delegates to it, including bounded native
output, cancellation, runtime checks and exact script identifiers. The managed
store uses the one packaged official catalogue and retains both upstream
licenses. An installed managed profile cannot be combined with a separately
bound external pack in one `Config`.

Saved preset format 3 adds the explicit managed profile. Formats 1 and 2 remain
readable; ordinary installed-model and external-pack records retain their
previous fields. Every import captures an immutable configuration. Existing
queues keep their saved selection, and runtime/model fingerprints are rechecked
before resumed work. Full backup validates the same preset decoder.

Model installation is refused before creating any folder or lock when its
destination is inside a sealed portable OCR runtime. The base runtime's entire
inventory continues to be verified when another model set is selected. A
completed byte copy remains below 100% until verification and durable manifest
activation return successfully.

This integration is covered by source tests and real local OCR fixtures. It
does not establish a new native Windows, NVDA, or language-quality acceptance
result; those require the corresponding actual acceptance runs.

## Earlier owner integration checks, 2026-11-26

The owner recorded **893 tests in 54.42 seconds** on the `7e01554` composition before this reconciliation, covering the
entire extraction suite, both retained OCR configurations, the shared native-UI
controller tests, Import Center, desktop handlers, managed OCR import, backup
reading state, and acquisition CLI integration. Real Tesseract fixtures exercised
English managed models and the existing verified English, Ukrainian and Slovak
pack path; synthetic fixtures remain identified in their tests.

A separate CLI, packaged-source and shared-progress compatibility run completed
**48 tests and 17 subtests**. These checks used the integrated source tree and
the existing local test environment. They do not claim an installed Windows
build, screen-reader output, or acceptance of the full language catalogue.
