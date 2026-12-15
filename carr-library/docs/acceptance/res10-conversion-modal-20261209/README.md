# Document conversion retains its originating library

## Accepted local source correction

The document conversion dialog previously checked its output against the current
library, then allowed OCR and converter pickers to change that library before the
worker was scheduled. The worker could use the original library's resource broker
while the output folder had become another library's private root. Nested menu
events could also open a second conversion, and late errors could overwrite a
successor operation's status.

The corrected route captures the library object, root, active workspace and
cancellation-event owner before opening its first dialog. It rechecks ownership
after each native picker boundary and configuration choice, keeps a modal-entry
guard, and refuses an expired queued operation before opening its broker. Worker
cancellation uses the same captured context. Post-dialog ownership failures leave
the successor's status alone; an initial busy action still gives its normal
explanation. Conversion without an open library remains supported.

The change is limited to `ui/document_conversion.py` and its existing conversion
UI test module. The complete Braille implementation, reading-copy handoff,
formats display and menu registration retain their original ASTs. No reader,
converter, model, data schema or output format was replaced.

## Primary results

Base: `a0d170d0dcdf2136c7d98b94f7b38f9a5ed39a92`.
Exact production/test blobs, SHA256 values, dependency versions and the command
are recorded in `validation.json`.

- The unchanged original UI module passed all 32 cases after the fresh test
  environment received its required dependencies.
- The initial 37 added regressions on unchanged production produced 35 failures
  and two passes. The original XML and log are retained.
- The first complete five-module run produced 259 passes and two dependency
  failures because the fresh environment did not yet contain PDFium. That result
  remains unchanged. One intervening shared disk-full attempt exited 120 with no
  result; it is not acceptance.
- After installing the pinned PDFium dependency and correcting the independent
  review's successor-status finding, the complete five modules passed **267
  cases, zero failures/errors/skips**, on Linux CPython 3.12.16 in 12.668 seconds.
  The original final XML and log are retained, without replacement of failures.

| Complete module | Passed |
| --- | ---: |
| `tests/conversion/test_conversion_ui.py` | 75 |
| `tests/conversion/test_conversion.py` | 43 |
| `tests/conversion/test_publication_text_identity.py` | 12 |
| `tests/conversion/test_reading_handoff.py` | 8 |
| `tests/ui/test_res13_braille_dialog.py` | 129 |

The new UI checks use controlled widgets and worker callbacks. The existing
conversion and reading-handoff modules also exercise real temporary synthetic
documents, source-byte preservation, publication, and saved reading copies.
This is local source acceptance; Windows keyboard/NVDA, real external converter
execution, final application installation and whole Plan 5 acceptance are not
claimed. The original model-quality and native requirements remain open.

All compressed files are byte-preserving copies of the named original receipts;
`validation.json` records both compressed and uncompressed SHA256 values. The
shared qualification should use these same five complete modules on its exact
combined source, without counting overlapping earlier checks as new criteria.

An independent read-only review accepted the final source scope and exact two
blobs, verified the primary 267-case JUnit and independently exercised five
ownership-helper observations. Its complete receipt is retained as
`independent-review.json`; it makes no native or whole-plan claim.
