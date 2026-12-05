# RES-10 — повторна перевірка підготовлених OCR-моделей, 2026-12-05

Base: `098aabc543b7abf463f89a4b183ca9e76cee3f27`, plan 5, ТЗ 10–11.
DONE — локальна source-регресія цілісності підготовлених моделей; не фінальне приймання OCR.

## Виправлення
`src/carr_library/extract/pinned_tessdata.py:stage_pinned_models`: попередня
реалізація хешувала прочитані байти джерела, але не перечитувала копію.
Fault injection після закриття файлового writer (не твердження про реальну
апаратну несправність): перевірка приймала змінені, обрізані, подовжені та
видалені підготовлені файли LSTM і OSD. Тепер після всіх записів перевіряє
розмір і SHA256 кожної копії, читаючи не більше 1 MiB за раз та не більше
очікуваного розміру + 1 байт на файл. Зберігає той самий deadline/cancel.
Моделі, політику, версію рушія та порядок мов не змінено. Це не гарантія
проти конкурентної same-user підміни після перевірки. Витрати читання
збільшуються на один прохід по підготовлених файлах; пікова RSS NOT_RUN.

`tests/extract/test_res10_pinned_staged_readback.py`: 9 FAIL / 2 PASS
на вихідній функції; 11 PASS / 0 FAIL на патчі (0.05 s). Вісім відмов
цілісності, дві позитивні перевірки, одне скасування. Синтетичні ваги
лише в fault tests; окремий нативний прогін використовує реальні моделі.
Штатні точки виклику: extract/page_ocr.py та extract/ocr_orientation_bridge.py.
У них ValueError/OSError від stage_pinned_models уже обробляються, а
InterruptedError передається далі. Повний маршрут PDF/journal NOT_RUN.

Точні blobs:
- base pinned_tessdata.py `13541a673d10fec4a9599879e7954ff90ec092e3`;
- candidate pinned_tessdata.py `b129bac6e85557e718e9ed694c57462f19c30b28`;
- test `e4f2c49ce21983a0ce4b225de3e038cba17a500c`;
- unchanged orientation.py `7c74ac06511153ce254193f5bf4e54b3d70bad8a`;
- unchanged ocr_orientation_bridge.py `4570018cda3fcbf1f132fea6d560a8b2cb972938`.

## Реальний локальний прогін
Linux, CPython 3.13.5, pytest 9.0.2, Tesseract 5.5.0, Pillow 12.3.0,
RapidFuzz 3.14.3, DejaVuSans, 240 dpi. Exact existing tessdata_fast
ukr/eng/slk and separate OSD, upstream revision
87416418657359cb625c412a48b6e1d6d41c29bd, Apache-2.0 as recorded in
OCR_MODELS.md. No new dependencies, model downloads, redistribution or
real/private library.

From carr-library:
```sh
PYTHONPATH=src python -m pytest -q tests/extract/test_res10_pinned_staged_readback.py
OMP_THREAD_LIMIT=1 PYTHONPATH=src python scripts/qualification/res10/short_direction_probe.py --out /tmp/short-direction.json
```

Actual execution used isolated baseline/candidate module trees with verified
Git blobs because full checkout DNS failed. New script blob
`26665e35d6f4ee8b30aa0ee722f4e63bbab432db`. Local primary JSON SHA256
`21122c328335fe2a830abded1c1f74bb111284e798a34b05cab5bd8e9502b673`.

20 independent synthetic short pages, 5 new strings × 4 rotations.
53 counted subprocess calls (excluding version query): 32 successful LSTM,
16 successful OSD, 4 OSD exit 1 for the very-short string, 1 inventory.
Stage and readback of all four exact real models took 0.089 s on this host.
All 20 input hashes unchanged. Raw baseline and diagnostic alternate remain
separate. OSD default threshold 15 unchanged: all 16 successful OSD results
are uncertain; diagnostic-only threshold 0 returns 16/16 correct angles
in this limited corpus. Eight 90/180 cases improve CER from 88.89–98.04%
to 0–3.92%; four 270 cases unchanged. Four very short cases have no angle;
two of them have CER 84.21%. These are not evidence for lowering the
production threshold; test false rotations on nontext and ambiguous scans,
and consider explicit manual review rather than automatic promotion.

Regression of existing #2225 diagnostic on patched stage: 16 cases, 55
counted subprocess calls (22 LSTM success, 17 inventory success, 12 OSD
success, 4 blank OSD failure). Executed prior script blob
`f9efda356bd63ab6665ae9ef9cfb95ffff55a4fd` with patched staging and exact
orientation bridge. All 16 cases match prior 13 selected fields; complete
JSON SHA256 independently identical
`2f2224b3f41fcf37eed8b79af20ab59cbace5bd2dcdb980a26baf451f7dc3a3e`.
This replay is not 16 new corpus cases.

OPEN — short/ambiguous scans, residual diacritics, integrated heterogeneous
import, library scale/recovery, actual Windows/NVDA, current full CI.
NOT_RUN — complete repository suite (DNS), actual native UI, full
application build/install and final delivery (owner instruction).
