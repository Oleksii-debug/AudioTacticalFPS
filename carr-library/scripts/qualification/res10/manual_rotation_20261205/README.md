# Explicit OCR rotation: source acceptance, 2026-12-05

This receipt covers an explicit 0/90/180/270-degree clockwise choice. It does
not claim automatic recovery of ambiguous short scans, representative OCR
accuracy, a Windows package result, or a native NVDA result.

Production checkpoint: `8e088d4bc5a4656824a47ac843fe23cd70ef0718`.
The public checkpoint `aeefc7d2ed64e956b28c1a35f004ad77a9b21345` has the same
tree, `a06ab0eaf8097c70f65b971ea332cbab99f124e0`.
The subsequent commit `7a4da10e05c81f215da08de39bab30815913f1d5` changes only
an existing test fixture. It changes no production code or test-function
assertions.

## Accepted component behavior

| Check | Observed result |
| --- | --- |
| Config, legacy presets, selector, EN/UK labels and exact default serialization | 485 passed |
| Six short English/Ukrainian scans at source rotations 90/180/270 | Explicit correction produced the expected synthetic text; every result still required review |
| Seven independent negative scans | Upright EN/UK, blank, nontext, symmetric numbers, mixed 0/180 and mixed 90/270 kept identical default/explicit-zero results |
| Wrong explicit choice and pixel ceiling | OSD did not replace selected baseline text; the existing pixel limit refused work before transformation |
| PDF, PNG and two-frame TIFF conversion | Original bytes unchanged; published reading-copy receipt retained manual transform, dimensions, hashes and coordinate frame |
| Actual automatic language review combined with manual rotation | PDF and raster region/crop coordinates referred to the transformed raster; OSD evidence bound its source hash/frame to that raster |
| Full and pending recovery | Exact request configuration and checkpoint survived review, restoration, publication and a second completed-receipt restoration; no passive OCR or duplicate publication |
| Independent reviewer probe | Actual PDF `/Rotate=90`, explicit 270, two real regional OCR candidates, correct OSD source hash/frame, unchanged original; 2.337 seconds, 181864 KiB peak RSS |

The 22 new native cases have a latest PASS result individually. Their completed
runs are retained separately; an earlier failing or terminated attempt has not
been relabeled as a successful run. `receipt.json` maps every unique test name
to its final successful run. `native-cases.json` retains all 22 raw observations,
including actual TXT/TSV and transform provenance where those were produced.
The wrong-choice and pixel-limit raw observations are supplemental replays of
the corresponding passing assertions.

The original asset hash remains separate from the source-render RGB hash and
the transformed RGB hash. OCR rectangles use the transformed frame after a
manual turn. OSD's confidence threshold remains 15; the independent language
review retains its 48-letter, 0.85-confidence and 0.2-margin guards. Manual
selection does not grant quotation authority.

## Short synthetic text observations

CER below is Levenshtein distance after whitespace normalization, divided by
the expected character count. Each English phrase has 22 characters and each
Ukrainian phrase has 19. These six small fixtures check the explicit transform;
they do not establish recognition quality for real books or other documents.

| Language | Source clockwise degrees | Explicit clockwise correction | Default CER | Explicit CER |
| --- | ---: | ---: | ---: | ---: |
| English | 90 | 270 | 0% | 0% |
| Ukrainian | 90 | 270 | 0% | 0% |
| English | 180 | 180 | 90.9091% | 0% |
| Ukrainian | 180 | 180 | 89.4737% | 0% |
| English | 270 | 90 | 90.9091% | 0% |
| Ukrainian | 270 | 90 | 89.4737% | 0% |

Expected phrases and exact native outputs are in `native-cases.json`. The
pre-existing `../short_direction_probe.py` was not changed or used to select
lower OSD thresholds.

## Preserved failures and corrections

`logs/` and `prior-failed-observations.json` retain the actual earlier results:

- The initial new multiline fixture yielded 15 passes and one failure because
  a short line correctly caused language abstention. The fixture was corrected
  before the production checkpoint; no detector guard changed.
- Two subsequent runner attempts ended with exit 137, one after 14 progress
  dots and one before a completed result. The host then disconnected. These
  attempts have no completed pytest success verdict.
- The first recovery run under `/workspace` stopped two cases at real disk
  admission, while 18 native cases passed. Available disk space was below the
  existing reservation. The same code passed with sufficient space under
  `/tmp`; no resource reservation was reduced.
- The first supervised raster automatic case correctly reported that its
  optional detector was unavailable. Isolated Python ignores PYTHONPATH-only
  dependencies. A private test interpreter made the existing local dependency
  packages visible through its normal site paths; the actual worker then
  passed. The PDF automatic case had already passed.
- The wider existing regression cohort initially reported 330 passes and
  three failures in `tests/conversion/test_automatic_ocr.py`. The identical
  three failures were reproduced on unmodified base
  `95e57b61d9202651b5b661fe6b970b5bb0bda816` in the same interpreter/model
  environment. Its wrapped text had a short final line, so the existing guard
  correctly refused the crop and the intended crop-cancellation path never
  started. The fixture-only commit uses the same three complete sentences,
  checks each line against the existing minimum and image bounds, and retains
  all test-function assertions. All six cases in that module then passed,
  including actual process cancellation. The entire 333-case cohort was not
  rerun after this test-only change.

## Reproduce the selected checks

Run from `carr-library/` with the project dependencies and optional
`ocr-language-detection` packages installed in the selected interpreter.
Native tests require actual local Tesseract, the exact English/Ukrainian Fast
and OSD models described in `receipt.json`, a Unicode font, and sufficient disk
for the unchanged resource reservations. Missing prerequisites are failures in
these selected tests, not skipped successes.

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
  tests/extract/test_manual_ocr_rotation.py \
  tests/ui/test_ocr_language_dialog.py \
  tests/ui/test_res13_ocr_selector_locale.py \
  tests/extract/test_ocr_languages.py \
  tests/extract/test_ocr_language_detection.py::test_manual_serialization_keeps_exact_nine_fields_and_automatic_is_opt_in

PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
  tests/extract/test_manual_ocr_rotation_native.py \
  tests/conversion/test_manual_rotation_conversion.py \
  tests/storage/test_manual_ocr_rotation_replay.py \
  --basetemp=/tmp/manual-rotation-native

PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q \
  tests/conversion/test_automatic_ocr.py \
  --basetemp=/tmp/manual-rotation-existing-raster
```

The exact local interpreter and model paths are retained in `receipt.json`.
All fixtures contain generated test text. No private document, paid API, new
model download, or external network recognition was used.
