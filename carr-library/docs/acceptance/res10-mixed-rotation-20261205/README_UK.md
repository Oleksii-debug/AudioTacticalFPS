# RES-10 — змішані повернуті скани (2026-12-05)

Base: `098aabc543b7abf463f89a4b183ca9e76cee3f27`.
DONE — компонентний реальний діагностичний прогін, не приймання якості OCR.
Точні blobs перевірено через git hash-object: orientation.py
7c74ac06511153ce254193f5bf4e54b3d70bad8a, ocr_orientation_bridge.py
4570018cda3fcbf1f132fea6d560a8b2cb972938, pinned_tessdata.py
13541a673d10fec4a9599879e7954ff90ec092e3.
Виконаний скрипт blob f9efda356bd63ab6665ae9ef9cfb95ffff55a4fd
(SHA256 2326119a3dd0d201f4ae949403f0be562f40d8351c7ae101c4fba32f7997ee03).
Локальний первинний JSON (22568 bytes) SHA256
2f2224b3f41fcf37eed8b79af20ab59cbace5bd2dcdb980a26baf451f7dc3a3e.
Linux, Tesseract 5.5.0, Pillow 12.3.0, DejaVuSans, 240 dpi, 1600x920 RGB,
ukr+eng+slk pinned Fast and separate pinned OSD (existing Apache-2.0 models).
Не завантажувалися нові моделі чи залежності. Синтетичний текст і Unicode-шляхи.

Відтворення з carr-library:
```sh
PYTHONPATH=src python scripts/qualification/res10/mixed_rotation_probe.py --out /tmp/res10-rotation.json
```

16 випадків, 55 subprocess викликів: 17 inventory exit 0, 22 LSTM exit 0,
12 OSD exit 0, 4 OSD exit 1 на білих сторінках. CER нормалізує пробіли,
але не діакритику, регістр чи пунктуацію. Шість запропонованих поворотів
піксельно ідентичні правильній орієнтації. Усі 16 оригіналів і базових
TXT/TSV збережено. У 10 випадках без пропозиції повороту новий
oriented.txt не створений.

| Layout | Rotation | OSD status | Confidence | Baseline CER | Candidate CER |
|---|---:|---|---:|---:|---:|
| dense | 0 | no_rotation_candidate | 22.73 | 1.4344% | — |
| dense | 90 | ocr_candidate | 22.10 | 90.9836% | 1.4344% |
| dense | 180 | ocr_candidate | 24.44 | 90.9836% | 1.4344% |
| dense | 270 | ocr_candidate | 22.07 | 1.4344% | 1.4344% |
| small_type | 0 | no_rotation_candidate | 24.94 | 2.6639% | — |
| small_type | 90 | ocr_candidate | 22.22 | 91.8033% | 2.6639% |
| small_type | 180 | ocr_candidate | 23.65 | 91.8033% | 2.6639% |
| small_type | 270 | ocr_candidate | 24.95 | 2.6639% | 2.6639% |
| short | 0 | uncertain | 4.60 | 3.7037% | — |
| short | 90 | uncertain | 4.54 | 96.2963% | — |
| short | 180 | uncertain | 4.43 | 96.2963% | — |
| short | 270 | uncertain | 4.61 | 3.7037% | — |
| blank | 0 | orientation_failed_or_timed_out | — | — | — |
| blank | 90 | orientation_failed_or_timed_out | — | — | — |
| blank | 180 | orientation_failed_or_timed_out | — | — | — |
| blank | 270 | orientation_failed_or_timed_out | — | — | — |

OPEN — short rotated scans: two 96.3% CER cases remained without alternate
OCR because OSD confidence <15. Do not lower this threshold without
independent false-rotation qualification; preserve baseline and review status.
OPEN — even the correctly oriented candidates still miss glyphs, e.g.
Ґрунтовні → Грунтовні, vŕba → vrba. Do not mark language quality DONE.
Four blank OSD failures are direct bridge observations, not PDF product
failures (page_ocr.py checks white raster before OCR).
Existing #2180 covers order/diacritics, not this rotation corpus.
No production behavior changed. Exact component invocation via real
orientation_candidate + actual staged Tesseract subprocesses; full
extract_page, import journal, Windows, NVDA, actual quote verification,
human scan quality and integrated CI NOT_RUN here. No final package built.
