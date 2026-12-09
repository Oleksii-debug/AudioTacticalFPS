# RES-10: 13 функціональних розділів — DONE, 9 грудня 2026

**Усі 13 наведених нижче розділів завершено в межах функціонального приймання вихідного коду.** Прийнято також фактичний Windows-маршрут імпорту, вибору OCR та озвучення NVDA і повну публікацію синтетичного корпусу з 5000 файлів. **RES-10 загалом і План 5 залишаються `IN_PROGRESS`: професійна якість OCR — `NOT_QUALIFIED`; фізичне ручне приймання з клавіатури, ручний NVDA та слухова оцінка — `NOT_RUN`.** Це окремі рівні доказу, збережені в [машиночитаному реєстрі](source-qualification.json).

«Резонанс» — платформа Sceneria Innovative Technologies; Carr є її колекцією, «Золотий нуль» — прикладом можливостей студії. Робота спирається на чинні адаптери форматів, Tesseract, чергу імпорту, сховища, журнали, source attestation і Windows/NVDA helpers. Фінальний застосунок не компілювали й не інсталювали; приватні бібліотеки та налаштування користувача не використано.

## Ревізії та доказ

- База цього запуску: `d2b9c47c17671494e05e9559504a672159fb920a` гілки `resonance/cloud-handoff`.
- Перевірений code candidate: [`1001ea59262e410b36f28f9bfba7902f6c95e313`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/1001ea59262e410b36f28f9bfba7902f6c95e313); Git tree `b16c5b9ede9ee2cc5e9ca83d25ec68a7b40e5bbe`; [PR #3667](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3667).
- GitHub підтвердив merge code PR: `d9477f717ae454b50e78801857630dc7b9eab7a7`.
- Exact-source Linux і Windows: [run 48330126923](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48330126923); Windows job `148395996525`, Linux job `148395995989`.
- Full5000: [run 48319866308, job 148359124249](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319866308/job/148359124249), фактично на `b08007313ec851379a5712ff1fdb11d91ec0288a`. Ідентичність runtime source, scale qualification, scale workflow, runner і залежностей до `1001ea5` звірено окремо. Цей job не названо запуском пізнішого whole-product commit.
- JSON зберігає **всі 469 SHA256 Python-файлів `src/`**, остаточні receipts кожного модуля, SHA доказів, exact commands і попередні невдалі результати.

Постійний [пакет первинних code evidence](https://chatgpt.com/library?file_id=libfile_02059d4e54548191aa6833b8ec8f7118&account_id=personal), SHA256 `14b30b83c57a08734625afb5c84d992ba9b146cd3ae860b5893a5a69fd1d48e3`, **14728737 bytes**, зберігає докази незалежно від строку доступності GitHub Actions artifacts. Це snapshot перевіреного коду `1001ea59262e410b36f28f9bfba7902f6c95e313` та code merge `d9477f717ae454b50e78801857630dc7b9eab7a7`; пізніше злиття лише документації до цього незмінного архіву не включене.

Підсумок без подвійного обліку: **99 унікальних source-модулів, 5617 PASS, 0 FAIL, 0 SKIP**, по одному останньому повному receipt на модуль exact candidate. Теми перекриваються за модулями. Повторні прогони, Windows/Linux і subtests не додаються до цієї кількості як нові унікальні тести.

| Окрема група доказів Windows1001 | Фактичний результат |
|---|---|
| Source suites Windows | 2006 PASS, 0 FAIL, 0 SKIP; у них уже є 89 контрактних cases picker |
| Фактичний native document journey | 89 checks; 9 входів → 6 публікацій, 1 дублікат, 2 контрольовані відмови |
| Незмінний типовий native Save As | 4 PASS |
| Windows rollback | 12 PASS |
| Контракти доказів NVDA | 114 PASS; це окремі тести, а не speech checkpoints |
| Фактичний OCR chooser для кожної локалі uk/en | 28 native checks, 6 запитів нативних клавіш, 8 свіжих speech checkpoints |

Ці рядки **не сумуються** з унікальним source ledger або між собою в єдину кількість «перевірених функцій».

Exact Linux ledger містить 96 модулів / 5503 PASS; ще три Windows NVDA contract modules дають 114 PASS, разом 99 / 5617. Додатковий exact1001 mixed512 завершився **1 PASS**, 512 originals / 1024 worker imports у двох scopes одного root та чотирьох колекціях. Перевірено 256 успішних exact TXT quote copies і 768 очікуваних відмов для unverified sources. Тривалість 589.808707398 с; query/preview/copy p50 0.0073750045 с, p95 0.0095610010 с на 1024 samples; GNU-time maxRSS 199244 KiB не є одночасною сумою дерева процесів. Цей окремий масштабний прогін не додає ще один унікальний source-модуль і не підміняє full5000.

## 13 завершених функціональних розділів

У таблиці всі шляхи наведено від `carr-library/`. Повні покрокові receipts, exact tested commit, stage log SHA та область кожної перевірки збережено в `source-qualification.json` → `topics`.

| № | Розділ | Статус | Конкретний результат | Модулі доказу |
|---:|---|---|---|---|
| 1 | TXT, BOM, Unicode-шляхи, raw offsets | **DONE** | потокове читання, зв'язок byte offsets із незмінним джерелом, checkpoint та повтор реєстрації. | `tests/ingest/test_streamed_text.py`; `tests/ingest/test_res10_txt_checkpoint_source.py`; `tests/ingest/test_txt_replay_registration.py`; `tests/citations/test_text_attestation.py` |
| 2 | PDF із текстовим шаром | **DONE** | фізичні сторінки, text-layer/source authority, межі імпорту й lifetime кожної спроби; атестація цитати за точним джерелом. | `tests/extract/test_page_ocr.py`; `tests/citations/test_pdf_review_attestation.py`; `tests/citations/test_res10_pdf_admission_native.py`; `tests/ingest/test_res10_pdf_boundary.py`; `tests/ingest/test_res10_pdf_attempt_lifetime.py` |
| 3 | Змішані native/OCR сторінки | **DONE** | окремі native й OCR маршрути, TSV text authority, покриття сторінок та відмінна геометрія фрагментів. | `scripts/qualification/res10/test_mixed_pdf_authority.py`; `tests/extract/test_page_ocr.py`; `tests/extract/test_res10_tsv_text_authority.py`; `tests/extract/test_ocr_page_coverage.py`; `tests/extract/test_res10_distinct_geometry.py` |
| 4 | Скани, повороти й відновлення | **DONE** | явна й автоматична орієнтація, conversion/review/replay, відновлення запиту та скасування OCR. | `tests/extract/test_manual_ocr_rotation.py`; `tests/extract/test_manual_ocr_rotation_native.py`; `tests/conversion/test_manual_rotation_conversion.py`; `tests/storage/test_manual_ocr_rotation_replay.py`; `tests/extract/test_res10_orientation_layout.py`; `tests/extract/test_ocr_orientation_cancellation.py` |
| 5 | DOCX, таблиці й ревізії | **DONE** | порядок читання, таблиці та комірки, видимість OOXML, cell/property revisions, grid та cell shape. | `tests/extract/test_docx_ordered.py`; `tests/extract/test_docx_dynamic_content.py`; `tests/extract/test_res10_docx_cell_revisions.py`; `tests/extract/test_res10_docx_property_revisions.py`; `tests/extract/test_res10_docx_grid.py`; `tests/extract/test_res10_docx_cell_shape.py`; `tests/extract/test_res10_ooxml_visibility.py` |
| 6 | EPUB, spine й anchors | **DONE** | порядок spine, resource identity, anchors, navigation/package structure та import/reader handoff. | `tests/extract/test_epub_ordered.py`; `tests/extract/test_epub_resource_identity.py`; `tests/extract/test_res10_epub_anchor_authority.py`; `tests/extract/test_res10_epub_navigation_structure.py`; `tests/extract/test_res10_epub_package_structure.py`; `tests/e2e/test_epub_import.py`; `tests/reader/test_res02_epub_contents_admission.py` |
| 7 | Tesseract, моделі й порядок мов | **DONE** | мовні параметри, detection/regions, pinned catalog/pack identities, dialog contracts та повнота training admission. | `tests/extract/test_ocr_languages.py`; `tests/extract/test_ocr_language_detection.py`; `tests/extract/test_ocr_language_regions.py`; `tests/extract/test_ocr_model_catalog.py`; `tests/extract/test_ocr_packs.py`; `tests/ui/test_ocr_language_dialog.py`; `scripts/qualification/res10/test_ocr_training_admission.py` |
| 8 | Пошкоджені й зашифровані файли | **DONE** | контрольована відмова пошкодженого/зашифрованого PDF/EPUB та некоректної архівної структури без публікації як успішного джерела. | `tests/catalog/test_metadata_preview.py`; `tests/citations/test_res10_encrypted_pdf_review.py`; `tests/citations/test_res10_pdf_admission_native.py`; `tests/extract/test_res10_epub_encryption_structure.py`; `tests/extract/test_res10_archive_extra.py`; `tests/e2e/test_res10_mixed_corpus.py` |
| 9 | Оригінал, raw, нормалізація, revision і цитата | **DONE** | окремі ідентичності й зв'язки original/raw/normalized/revision; точний source snapshot; TimeoutError/InterruptedError не втрачаються. | `tests/conversion/test_publication_text_identity.py`; `tests/conversion/test_reading_handoff.py`; `tests/citations/test_text_attestation.py`; `tests/citations/test_streamed_text_attestation.py`; `tests/citations/test_res10_same_edition_revision_snapshot.py`; `tests/citations/test_res10_file_attestation_signals.py`; `tests/ingest/test_import_replay_identity.py` |
| 10 | Бібліотеки, колекції й метадані | **DONE** | scope/collection membership isolation, metadata integrity, backup roundtrip та повтор імпорту без змішування ідентичностей. | `tests/e2e/test_res10_mixed_corpus.py`; `tests/catalog/test_application_metadata_integrity.py`; `tests/catalog/test_metadata_backup_roundtrip.py`; `tests/catalog/test_metadata_preview.py`; `tests/catalog/test_epub_metadata.py`; `tests/ingest/test_import_replay_identity.py` |
| 11 | Масовий імпорт, дублікати й повтор | **DONE** | чинні plan/queue/dedup/replay; sealed synthetic queue fixtures; окремо фактична публікація 4994 із 5000 файлів, повтор без додаткових публікацій. | `tests/e2e/test_res10_mixed_corpus.py`; `tests/ingest/test_batch_scan.py`; `tests/ingest/test_res10_batch_scale.py`; `tests/ingest/test_res10_profile_duplicate_identity.py`; `scripts/qualification/res10/test_scale_preflight.py` |
| 12 | Stop, process death, restart та цілісність | **DONE** | cancel/crash/checkpoint/source-control contracts; у full5000 4 actual coordinator process deaths та 2 cooperative pauses; повтор із тими самими request/edition/revision, SQLite integrity та без дублів. | `tests/ingest/test_res10_batch_crash_matrix.py`; `tests/ingest/test_res10_txt_checkpoint_source.py`; `tests/ingest/test_res10_journal_strict.py`; `tests/ingest/test_res10_checkpoint_canonical.py`; `tests/ingest/test_retained_assets_recovery.py`; `tests/ingest/test_import_replay_identity.py`; `scripts/qualification/res10/test_process_death_corpus.py`; `tests/citations/test_res10_file_attestation_signals.py` |
| 13 | TXT понад 64 MiB та lifetime растрів | **DONE** | потоковий великий TXT, обмежений lifetime page/orientation/region raster objects і admission preflight. | `tests/ingest/test_streamed_text.py`; `tests/extract/test_res10_page_raster_lifetime.py`; `tests/extract/test_res10_orientation_raster_lifetime.py`; `tests/extract/test_res10_region_crop_lifetime.py`; `scripts/qualification/res10/test_scale_preflight.py` |

Для розділів 11–13 окремий доказ — `scripts/qualification/res10/test_scale_publication.py` і terminal receipts трьох профілів. DOCX, EPUB та PDF перевірено на перелічених синтетичних структурах; це не заява про перебір усіх документів чи всіх можливих пошкоджень формату.

## Фактичний імпорт і публікація 5000 файлів

| Профіль | Входи | Публікації | По scope | Batches | Fixture + import + перевірка | Статус |
|---|---:|---:|---|---:|---:|---|
| smoke | 56 | 50 | 25 + 25 | 3 | 31.213 с | PASS |
| boundary | 1032 | 1026 | 513 + 513 | 11 | 652.911 с | PASS |
| full | 5000 | 4994 | 2497 + 2497 | 41 | 3252.210 с | PASS |

У кожному профілі є ще **4 duplicate і 2 rejected**; решта failed/quarantined/queued/running/excluded дорівнює нулю. Full має **9988 memberships у чотирьох колекціях**, по дві колекції на scope. Це **два логічні scopes одного фізичного LibraryApp root зі спільною SQLite**, а не два окремі дискові корені. Окремий ambiguity-корпус нижче справді використовує два фізичні корені.

Full містить 1250 TXT, по 1248 digital PDF, DOCX і EPUB; ще чотири дублікати й два пошкоджені входи доводять загальну кількість до 5000. Використано Unicode-шляхи, source SHA і retained originals, source markers у preview/search, page digests, disjoint edition/revision IDs, пагінацію, foreign keys та `integrity_check`. Повтор batch не створив додаткових публікацій. Повний пофайловий пошук є edition-scoped; окремі unscoped queries і джерело за межею 500 записів перевірено додатково. Поле `whole_collection_search_editions=2497` означає розмір каталогу, а не 2497 незалежних unscoped searches.

У full реально виконано **4 завершення coordinator process**: по два на scope, до worker resume з exit 78 і після успішного commit перед оновленням batch row з exit 79. Повтор використовував ті самі request/edition/revision. Додатково — **2 кооперативні паузи після 8 complete**, повторне відкриття LibraryApp і штатне продовження. Це source API/process boundaries; фізичне зникнення живлення та desktop-клавіша Stop цим тестом не перевірялись.

| Метрика full | Фактичне значення | Межа висновку |
|---|---:|---|
| Parent high-water RSS | 315969536 bytes, 301.33203125 MiB | Один процес; не загальна пам’ять дерева |
| Найбільший high-water RSS reaped child | 315969536 bytes | Не додається до parent RSS |
| Оригінали: logical / allocated per path | 50720534 / 61440000 bytes | Allocation може повторно врахувати hardlinks |
| Фінальний library root: logical / allocated per path | 100092225 / 121638912 bytes | 10035 regular files |
| Volume samples / мінімальний sampled free space | 45 / 93917839360 bytes | Фазові виміри всього тому, не миттєвий peak |

Ресурсного RSS gate або SLO у full немає. Окремий test TXT понад 64 MiB контролює Python allocations, не повний native RSS. У цьому 5000-корпусі одна початкова revision на документ і digital PDF; багаторевізійні, encrypted та raster OCR сценарії належать іншим модулям. OS: Ubuntu 24.04.5 LTS, runner image `ubuntu-24.04 / 20261129.29.1`, Python 3.11.18, pytest 9.0.2. CPU, фізична RAM і filesystem type — `NOT_RECORDED`.

Full runner завершився **1 passed in 3253.03s**, `pytest_exit=0`, без skips. Внутрішні 3252.210 с охоплюють створення fixture й перевірку, тому не є чистою швидкістю імпорту. Full artifact `16298187675`, ZIP SHA256 `9a0d6e119a674d4a94faac8d1ed0fd1507ecdf5e7a741b29ab4705576ae7fdcb`, `final.json` SHA256 `fad98d7c82145eed52dbf742ecc8b396c2315de570d3a74b82443742ad2e234c`. Профілі не зараховуються як різні незалежні release-корпуси.

## Windows: native Open, OCR chooser і фактичне озвучення NVDA

У Windows1001 реально натиснуто Space на owned «Add files» двічі та «Start queued files»; перевірено Escape, порожній план після скасування й native accept дев’яти Unicode-шляхів. Для обходу підтвердженого обмеження поля імені використано чинний picker: перехід до спільної папки, Enter, Alt+D з перевіркою actual address EDIT (`AutomationId=41477`, `Name=Address`, окремий RuntimeId, PID і focus), Alt+N, quoted basenames, Enter. Saved plan точно відповідає всім дев’яти resolved paths. Child cleanup і watchdog обмежені часом та своїми ресурсами; late success не може стати PASS.

Шість форматів TXT/PDF/DOCX/EPUB/HTML/Markdown відкрито чинним native reader. TXT має підтверджене exact source evidence; решта маршрутів не отримують помилкове `source_verified=true`. Пошкоджений DOCX має `rejected`, encrypted PDF — `failed`, без успішної публікації. Ці стани навмисні й відрізняються від результатів окремого full5000 fixture.

Для локалей продукту **uk та en** отримано по **28 native OCR checks, 6 key requests і 8 speech checkpoints**. Passive observer перевіряє свіжість, own PID/HWND, focus/state і завершену batch eSpeak; чужий focus/speech або observer stop перериває доказ. На кожній локалі звірено 31 source-module hash. NVDA **2026.3.2**, executable SHA256 `23cadc236ad260d237c3ae3e6f2f3a58fc669f8bde6d9529a680a5a921037871`; **NVDA UI English** в обох випадках. Voice language: `uk` та `en-gb` відповідно. Українські назви контролів і англійські role/state words у transcript не маскуються як повністю український UI NVDA.

Loopback PCM має ненульовий сигнал: uk — 1200142 nonzero samples, peak 0.801464; en — 1107872, peak 0.701733. Це **сукупний PCM усього маршруту**. Він не доводить аудіоідентичність кожного checkpoint або людську оцінку розбірливості. Обидва owned NVDA завершились exit 0 без forced termination, audio resources закрито. Actual synth speech route — PASS; manual NVDA, фізична клавіатура та слухова оцінка — NOT_RUN. Це також не приймання сценічного синтезу чи клонованого голосу.

## Tesseract, навчальний корпус і якість OCR

Native preparation для UKR/SLK завершено: **3920 / 3724 serialized records**, **252 / 238 LSTMF**, **14 font/size groups на мову**, по 280 / 266 точних corpus lines у кожній групі. У [run 48314506803](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48314506803) використано Tesseract **5.3.4**. Actual embedded PNG pixels і box-text labels перевірено до оптимізатора; `corpus_coverage_match=true`, `donor_receipts_match=true`, суперечностей same-pixels/different-truth немає. Receipt byte-for-byte збігається з попереднім успішним run 48312255216. Повтор не подвоює кількість унікального корпусу. Optimizer training і якість нової моделі цим admission run не перевірялись.

Для exact `1001ea5` також підтверджено terminal SUCCESS [run 48330126940](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48330126940). Детальний незалежний аудит receipts виконано на `d64963a`, run 48322194779; `binding-1001ea5.json` доводить тотожність workflow, qualification і runtime source. Під час завершального звірення перевірено terminal metadata та source binding; усі 490 LSTMF samples повторно не переаудитували й нової якості розпізнавання не заявляли.

Окремі реальні language-order probe використовують Tesseract **5.5.0**, pinned fast model SHA, чотири font SHA, 72 однакові растри й 252 recognition calls. Збережений custom `next100` перевірено без нового навчання чи встановлення production model: payload SHA256 `44bf234a7e477d5b9effd23783a422110214a47bae59646b2c08f5f52764286b`. У цій перевірці замінено лише UKR на custom next100; ENG і SLK зберегли pinned fast bytes. Усі 72 raster SHA, 252 case keys і ground truth збіглися з baseline; baseline повторно не виконували. Команда завершилась exit 0 за **30.462 с**.

| Мова / порядок | Pinned fast baseline CER | Existing next100 CER | Точний текст next100 |
|---|---:|---:|---:|
| `ukr` | 6.176% | 1.765% | 0/12 |
| `eng` | 0.000% | 0.000% | 12/12 |
| `slk` | 1.460% | 1.460% | 0/12 |
| `ukr+eng+slk` | 5.071% | 7.950% | 1/36 |
| `ukr+slk+eng` | 3.591% | 8.827% | 1/36 |
| `eng+ukr+slk` | 5.126% | 11.404% | 0/36 |
| `eng+slk+ukr` | 4.688% | 15.378% | 0/36 |
| `slk+ukr+eng` | 3.783% | 12.007% | 0/36 |
| `slk+eng+ukr` | 3.783% | 14.995% | 0/36 |

Single-UKR покращив CER, але з 12 текстів жоден не став точним. Ґ: 24/24 hits і 2 false positives; ґ: 22/24. Усі шість mixed orders погіршили CER. Словацька ĺ залишилась 0/12. **Next100 — NOT_QUALIFIED, залишається в карантині.** Metric — чинна NFC/whitespace-нормована символьна відстань; raw OCR збережено без виправлень. Це відомий дослідницький корпус, не новий незалежний release holdout. Повний повторний аудит derivative/license chain — NOT_RUN, бо залежні архіви prior16/prior14 відсутні; їхні відомі manifest hashes не підміняють самі матеріали.

Окремий `ocr_ambiguity_publication.py` виконав **12 actual OCR imports шести PDF у два фізично незалежні корені та чотири колекції**. Усі 12 лишилися в карантині, публікацій 0; відхилено 6 reviews іншого source checksum і 2 непідтверджені reviews. U+2019/U+02BC мають однакові пікселі у трьох парах, engine повертає U+0027; точні типографічні слова 0/12. Source/receipt/revision/reopen/replay контракт — DONE; професійна OCR-якість — NOT_QUALIFIED. Нормалізацією цю втрату не приховано.

## Виправлення та збережена історія FAIL

| Підтверджена проблема | Зміна й перевірка |
|---|---|
| Source attestation поглинала керівний `TimeoutError` як `OSError` | Той самий exception instance передається далі; original/SQLite/історія повтору збережені. Baseline 13 FAIL / 26 PASS → 39 PASS |
| Неповний self-consistent training manifest і box labels | Перевірено exact corpus Counter для кожної заявленої font/size group та відновлення UTF-8 truth із labels; wrapper відновлює entrypoints і argv. Нові 16 cases до патча: 13 FAIL, 1 ERROR, 2 PASS; після патча весь комплект 35 PASS |
| Positive native-language fixture не мала достатнього незалежного line context | Уточнено детерміноване розміщення glyphs/canvas; старий короткий текст збережено як negative contract; accepted-region check не послаблено; 10 native cases PASS |
| Застарілі queue fixtures не мали чинних sealed receipts | Fixtures узгоджено з реальним schema; відсутній/чужий proof відкидається. Baseline 4 FAIL / 24 PASS → 30 PASS |
| Optional runtime activation повертала None, cleanup безумовно викликала close | Початковий Windows500d залишився FAIL. Чотири regressions: baseline 2 FAIL / 2 PASS, після виправлення повний модуль 53 PASS; Windows1001 повністю PASS |
| Native Open на d649/b500 не приймав дев’ять довгих absolute paths | Попередні Windows runs залишаються FAIL. b500 зафіксував expected prefix 288 / actual length 259 / first difference 259. Directory + basenames маршрут на 1001 пройшов actual picker; generic Save As 4 PASS |
| Watchdog/late-success могли дати неправдиве приймання | Deadline перевіряється до send і після wait; після cancel/join повторно перевірено expiry; source regressions та actual1001 PASS |
| Локальний full5000 завершився без JUnit/final.json | Старий запуск лишається FAIL/incomplete: 3393 complete у збережених batches, причина UNDETERMINED. Виправлено діагностику child returncode; actual os._exit(0/23) regressions; незалежний повний CI PASS |

Початковий локальний source run із невдалим `test_res10_batch_scale.py`, baseline logs, Windows failures і втрачений local5000 збережено в JSON. Відсутній JUnit не перетворюється на PASS навіть при exit 0. Faulthandler dump через 120 с не є доказом timeout чи OOM; такої причини попередньому падінню не приписано.

## Фактичні команди та артефакти

Повні source-команди взято з immutable workflow exact1001 і збережено в JSON → `topic_execution_stages`, разом із env та SHA stage logs. Кожний модуль має фактичний PASS/FAIL/SKIP, exit і тривалість; це не намір майбутнього запуску.

Команда full-профілю у `carr-library/`:

```bash
RES10_PUBLICATION_PER_FORMAT=1248 RES10_SUITE_TIMEOUT=12600 \
RES10_PUBLICATION_REPORT="$PWD/res10-publication-results" \
python -B -c 'import os; from scripts import ci_check; ci_check.SUITE_TIMEOUT_SECONDS = int(os.environ["RES10_SUITE_TIMEOUT"]); raise SystemExit(ci_check.main())' \
  --jobs 1 scripts/qualification/res10/test_scale_publication.py
```

Фактична перевірка завантажених receipts, без повторного імпорту:

```bash
python -B /workspace/scratch/9b57d8f2c4ee/res10-evidence/scale-ci-b080073/verify_receipts.py smoke boundary full
```

Обидва підсумки PASS/exit 0; actual full runner — 1 PASS, source unique ledger — 5617 PASS. Native admission commands і exact next100 argv/env/exit збережено у відповідних JSON sections. Windows native controls і NVDA підтверджено logs/artifact `16298261902`, SHA256 ZIP `78b4e10d7c2396233135ae91b2c9d6bd8517db68c0947130438e1cefd3ffa92b`.

## Продовження після цього приймання

Прийняті **13 функціональних контрактів, Windows1001 і full5000 b080 залишаються DONE**. Рекомендація для наступного запуску: не переобліковувати їх як нову роботу. Повторювати зачеплений маршрут після зміни його коду чи залежностей або появи нового підтвердженого дефекту; збіг компонентних SHA зберігає область чинного доказу.

Три відкриті незалежні scope:

1. Actual OCR UKR/SLK та змішаних мов: усунути підтверджену деградацію; next100 не підвищувати до production.
2. Незалежний корпус для приймання й повний ланцюжок походження, прав і ліцензій моделі.
3. Фізичне ручне Windows/NVDA/keyboard приймання та людська слухова оцінка на потрібному обладнанні.

Загальні release plans не перейменовано. Професійна OCR-якість, ручне приймання і готовність усієї платформи не випливають із source PASS. Фінальні build/install залишаються **NOT_RUN за вказівкою власника**.
