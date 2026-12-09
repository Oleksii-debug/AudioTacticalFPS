# RES-10: завершення перевірки імпорту й OCR, 9 грудня 2026

Базова робоча гілка: `resonance/cloud-handoff`, SHA
`d2b9c47c17671494e05e9559504a672159fb920a`. Канонічну `carr-library` та
`main` цей обсяг не змінює. Використано чинні адаптери документів, Tesseract,
чергу, сховища, журнал, атестатори цитат і джерельні Windows/NVDA helpers.

## Завершений джерельний обсяг

`DONE` нижче означає названий контракт вихідного коду. Це не статус усього
Плану 5, усіх напрямів платформи або фінальної поставки.

- **DONE — керувальні винятки атестації джерела.** `TimeoutError` з callback
  більше не поглинається загальним `OSError` у file-backed TXT/PDF. Зберігається
  сам об'єкт винятку, джерело та SQLite; успішний повтор не змінює історію.
  Нові 39 випадків: на базі 13 FAIL / 26 PASS, після виправлення всі PASS.
  Нативний результат worker `timed_out` цим патчем не перейменовано.
- **DONE — повнота native training admission.** Підписи Tesseract boxes мають
  точно відтворювати UTF-8 ground truth. Корпус має повністю покривати кожну
  замовлену пару font/size; самозгоджений неповний manifest не приймається.
  Wrapper відновлює попередні entry points і `sys.argv` після успіху та помилки.
  35 тестів PASS; 192 фактичні серіалізовані рядки збереженого архіву перевірені.
  Це розширення вже інтегрованого #3522, а не повторне зарахування його роботи.
- **DONE — актуальні fixtures native language detection і великої черги.**
  Позитивні OCR рядки мають достатній окремий мовний контекст; старий короткий
  рядок перевіряється як реальна негативна гілка. 10 native tests PASS.
  Черга створює справжні synthetic sealed revisions/receipts/memberships:
  1200 файлів, 2400 рядків, 600 завершених публікацій; відсутній або чужий
  publication proof відхиляється. 30 state/scale tests PASS.
- **DONE — недопущення хибного NVDA evidence.** Новий OCR helper повторно
  використовує existing owned runtime, passive synthesizer observer, native
  keyboard journey та audio capture. 49 його контрактів і 61 суміжний контракт
  PASS. Окремі 193 успішні subtests не додано до кількості test cases.
  Фокус, стороннє мовлення або зупинка observer не дозволяють зарахувати
  завершення іншого висловлювання як потрібне озвучення OCR.

Повний локальний результат за останнім повним прогоном кожного модуля:
**97 різних модулів, 5477 PASS, 0 FAIL, 0 SKIP**. У початковому 91-module
прогоні збережено падіння старого fixture `test_res10_batch_scale.py`; його
повністю повторено після виправлення разом із `test_res10_batch_state.py`.
Повторні запуски не додаються до унікальної кількості. Профіль: Linux,
CPython 3.12.16, pytest 9.0.2; actual OCR — Tesseract 5.5.0 та чинні pinned
`tessdata_fast` bytes. Команди запускають `scripts/ci_check.py` на явно
перелічених повних модулях. У [машинному звіті](source-qualification.json)
збережені всі модулі, їхні результати й SHA256 кожного Python source файла.

## 13 пунктів одного функціонального приймання

Це пункти запиту RES-10, не нові 13 напрямів або 13 окремих релізних планів.
Повна прив'язка до виконаних модулів є у `source-qualification.json`.

| № | Пункт | Контракт source |
|---|---|---|
| 1 | TXT, BOM, Unicode-шляхи та точні offsets | DONE |
| 2 | PDF із текстовим шаром і фізичними сторінками | DONE |
| 3 | Змішані native/OCR сторінки та TSV authority | DONE |
| 4 | Скани, повороти, пресети й відновлення | DONE |
| 5 | DOCX, таблиці, комірки й ревізії | DONE |
| 6 | EPUB spine, anchors, navigation і reading handoff | DONE |
| 7 | Моделі, SHA256, порядок мов і training admission | DONE |
| 8 | Пошкоджені й зашифровані джерела | DONE |
| 9 | Оригінал, raw OCR, нормалізація, revision і точна цитата | DONE |
| 10 | Ізоляція бібліотек, колекції й метадані | DONE |
| 11 | Масовий імпорт, дублікати й повтор | DONE; повний 5000-file run окремо |
| 12 | Stop, process death, restart та цілісність | DONE; фізичне зникнення живлення NOT_RUN |
| 13 | Streamed TXT понад 64 MiB і lifetime растрів | DONE; виміри 5000-file run окремо |

## Фактичний OCR та межа точності

`ocr_ambiguity_publication.py` виконав **12 ізольованих actual OCR imports**
шести synthetic PDF у дві фізично окремі бібліотеки та чотири колекції.
Перевірені обидва порядки `ukr+eng` і `eng+ukr`, незмінні оригінали, raw OCR,
checkpoint hashes, reopen/replay та SQLite integrity. Усі 12 результатів
залишилися в карантині; автоматичних публікацій — 0. Відхилено шість review
із checksum іншого джерела та два непідтверджені review.

**Контракт публікації DONE; професійна OCR-якість NOT_QUALIFIED.** У трьох
парах U+2019/U+02BC мають однакові пікселі; рушій видав U+0027. Точних
типографічних збігів слів — 0/12. Неоднозначність не прихована Unicode
нормалізацією та не перетворена на автоматичне підтвердження цитати. Цей
контрольний негативний корпус сам по собі не є кваліфікацією різнорідних сканів.

Відтворення з `carr-library/`, у новому output, з наявними pinned models:

```bash
PYTHONPATH=src:. OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 \
python -B scripts/qualification/res10/ocr_ambiguity_publication.py \
  --out /absolute/new/synthetic-qualification --max-seconds 300
```

`TESSDATA_PREFIX` має вказувати на перевірені чинні models. Не використовувати
`-O` чи `PYTHONOPTIMIZE`: assertions є частиною qualification. Дедлайн
кооперативний; finite worker deadlines та resource admission залишаються чинними.

## Окремі фінальні кваліфікації

До появи terminal evidence точного candidate наступні рядки не є DONE:

- Повна публікація 5000 synthetic files: `test_scale_publication.py`,
  `RES10_PUBLICATION_PER_FORMAT=1248`; 4994 унікальні документи розділено між
  двома scopes, чотири дублікати й два відхилені джерела. Це не 9988 повторних
  публікацій у дві бібліотеки. Чинний opt-in long-suite profile з
  `res10-scale-publication.yml` зберігає strict JUnit/offline/cleanup policy.
- Повна native preparation ukr/slk: чинний `res10-exact-replay.yml` вимагає
  відповідно 3920/3724 серіалізованих рядків, exact coverage та відсутність
  optimizer/adapted checkpoint у prepare-only route.
- Windows controls та actual NVDA OCR у двох локалях:
  `res10-exact-source.yml`, свіжий source-only Python і owned portable NVDA.
  Для кожної локалі необхідні 8 fresh speech checkpoints, 6 native key
  requests, non-silent captured render PCM, exact transcript/WAV hashes,
  звичайний NVDA shutdown та cleanup лише власного audio endpoint.

Підготовлено код і CI-команди; фактичні результати цього candidate фіксуються
у PR та artifacts відповідних runs. `manual_nvda`, physical keyboard/hearing,
людське приймання різнорідної OCR-якості — **NOT_RUN**. Фінальні build/install
застосунку — **NOT_RUN за вказівкою власника**. Загальний RES-10/План 5 лишається
`IN_PROGRESS` до окремого приймання цих ширших вимог.
