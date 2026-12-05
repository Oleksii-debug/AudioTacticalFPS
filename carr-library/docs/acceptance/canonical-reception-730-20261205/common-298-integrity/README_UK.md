# DONE: перевірка цілісності зведеного коміту 298fb737

Точний опублікований коміт: `298fb737a7db456c369206512faabd2d91eb13a8`.
Дерево: `32a53e1b12934a9ec630787d6fd8aef54acc8319`.
Перевірено ті самі 16 модулів після змін import/publication, named-voice, clip consolidation та installed multiprocessing guard. Відносно попереднього ef54 змінено вісім входів кваліфікації; їхні попередні й поточні SHA256 наведено в `source-acquisition-and-delta.json`. Окремі вже опубліковані набори 49 та 1813 цим запуском додатково не викликалися.

## Фактичний результат і збережена невдача

Початковий source-прогін виконав усі 16 модулів один раз: **14 PASS / 2 FAIL**, 2571 успішний випадок, 3 помилки, 0 SKIP, exit 1, 307.063587 с. Його `source-strict.json`, повний стиснений stdout і receipts залишено без переписування.

Три невдалі випадки зупинилися на ResourceBroker до початку важкої роботи:

- `test_res02_capture_original.py::test_streamed_text_keeps_its_existing_independent_attestor`: у повідомленні прямо зазначено недостатній фактичний вільний диск.
- `test_reading_desk.py::test_unreviewed_pdf_reading_does_not_mint_quote_authority`: timeout допуску спільних ресурсів.
- `test_reading_desk.py::test_docx_reading_is_explicitly_unpaginated_and_unverified`: timeout допуску спільних ресурсів.

Запит імпорту резервував 1 476 395 008 байтів для бібліотеки й 536 870 912 для тимчасових даних на тому самому томі, додатково зберігаючи штатний резерв. Вільного простору було недостатньо. Перевірка великої книги на 330 сторінок при цьому пройшла; її штатний 60-секундний бюджет не змінювався.

Після видалення лише підтверджених застарілих тимчасових копій повторено **тільки два повні невдалі модулі** з тим самим кодом, середовищем і лімітами: **27 + 32 = 59 PASS**, 0 FAIL/SKIP, exit 0, 18.483419 с. Журнали повтору містяться в `source-failed-retake/`.

`source-combined.json` та відтворюваний `combine_source.py` поєднують 14 початкових успішних модулів із цими двома фактичними повторами. Підсумок source-покриття — **2574 унікальні успішно перевірені випадки**. Було 2633 фактичних виконання source-випадків з урахуванням повтору; три початкові невдачі збережено. Це не заява про безпомилковий перший прогін.

Зі свіжовстановленого wheel весь набір запущено один раз: **16/16 модулів, 2574 PASS, 0 FAIL, 0 SKIP, exit 0**, 69.433932 с. Усі 16 дочірніх процесів підтвердили точні байти й походження **479 Python-файлів**. Ці 2574 випадки є тим самим набором у другому режимі; їх не додають до унікального source-покриття.

## Середовище й допуск ресурсів

Обидві фази використовували незмінний `scripts/ci_check.py`, `--jobs 1` і стандартні бюджети; встановлений режим додатково мав `--installed`. Резерв диска 256 MiB не зменшували. Не застосовували імпортне prebinding або заміну механізму завантаження пакетів.

Новий власний venv, read-only view на вже наявні залежності, ізольована перевірка походження дев'яти модулів і фактичний `pip check` записані у відповідних JSON. Старий каталог із застосунком не додано до sys.path. До встановлення carr_library і bootstrap були відсутні. Завантажень або змін спільного test-env не було.

Source та його точковий повтор працювали на `/tmp` (device 39). Для installed parent надав окремий справжній writable volume: `/resonance-work-65d05310cdc5/reader-298-temp` (device 34, mode 0700). Змінено тільки TMPDIR/TEMP/TMP, тож штатний driver сам розмістив там tempfile/pytest basetemp. Перед запуском фактично було 4935553024 вільних байтів, після — 4935553024. Усі суми резервування й обмеження залишилися початковими; це явна зміна місця зберігання, а не підміна показника диска.

Поточний незмінний harness створює приватний `INSTALLED_SPAWN_MAIN` для ordinary installed режиму: до unpickle multiprocessing-цілей він прив'язує carr_library/bootstrap до вже перевірених installed roots і відновлює порядок шляхів тестів. Окрему кількість фактичних spawned-процесів ці журнали не повідомляють; її не вигадано. Дев'ять прямих isolated-origin перевірок включали `audio.capture_process` і новий `ingest.publication_settlement`.

## Модулі

| Модуль | Source PASS після врегулювання | Installed PASS | Source-доказ |
| --- | ---: | ---: | --- |
| `tests/audio/test_res08_declared_extent.py` | 40 | 40 | Початковий прогін |
| `tests/audio/test_res08_matroska_extent.py` | 54 | 54 | Початковий прогін |
| `tests/audio/test_res08_avi_extent.py` | 9 | 9 | Початковий прогін |
| `tests/audio/test_media_conversion.py` | 38 | 38 | Початковий прогін |
| `tests/audio/test_res08_mov_extent.py` | 168 | 168 | Початковий прогін |
| `tests/audio/test_res08_asf_extent.py` | 672 | 672 | Початковий прогін |
| `tests/reader/test_res02_capture_original.py` | 27 | 27 | Повтор після допуску диска |
| `tests/citations/test_text_attestation.py` | 20 | 20 | Початковий прогін |
| `tests/citations/test_res10_attestation_cancellation.py` | 1403 | 1403 | Початковий прогін |
| `tests/reader/test_book_source.py` | 21 | 21 | Початковий прогін |
| `tests/reader/test_reading_desk.py` | 32 | 32 | Повтор після допуску диска |
| `tests/reader/test_res02_desk_admission.py` | 23 | 23 | Початковий прогін |
| `tests/reader/test_res02_ordered_selection_snapshot.py` | 17 | 17 | Початковий прогін |
| `tests/conversion/test_publication_text_identity.py` | 12 | 12 | Початковий прогін |
| `tests/conversion/test_conversion.py` | 30 | 30 | Початковий прогін |
| `tests/conversion/test_reading_handoff.py` | 8 | 8 | Початковий прогін |

Інвентарі джерел до й після всіх фаз збігаються з точним комітом. Початковий повний source-інвентар, складений результат і installed-інвентар однакові. Source/test/harness-код не редагували.

## Збережений wheel

- Шлях: `/workspace/scratch/65d05310cdc5/installed-298fb737-qualification/dist/universal_research_library-0.2.0.dev3-py3-none-any.whl`.
- Розмір: 2767625 байтів.
- SHA256: `6e1ad37ea594dbfc87487fd70d01367ab9ad201458300e864522ed54000bd8d8`.
- Склад: **551 payload-файл / 479 Python-файлів**.
- Приватний reader helper і новий `ingest/publication_settlement.py` включені.

Штатний `source_wheel.verify_application_wheel` перевірив свіжу збірку та точну збережену копію безпосередньо проти опублікованого 298fb737. Повторної збірки для прив'язки не було. Три історичні wheel c1d6, adf9 та 69a59b17 збережені з початковими SHA256. Лише відтворюваний build-source/archive видалено після перевірки, щоб звільнити місце; готовий wheel і всі незамінні докази залишені.

`build_exact.py` має лише аргумент власного доказового wrapper для явного `source-combined.json`; він не змінює продукт або ci_check. `wheel-source-verification.json` прямо фіксує SHA цього складеного source-доказу. Його поле `free_workspace_bytes_after` вимірює файлову систему каталогу repo, тобто `/tmp` у цьому запуску.

## Збереження й межі

Шість повних stdout-журналів збережено без втрат у `.gz`, перевірено відновлення байтів, довжини та SHA256. `compressed-log-verification.json` містить ці прив'язки, `manifest.json` — усі компактні файли. Відкриті журнали залишаються в task-specific temporary evidence; wheel збережений окремо від пакета.

Це Linux source/installed кваліфікація конкретних 16 модулів. Windows, кінцевий інсталятор, фізичне відтворення/NVDA, ліцензований SAPI4 PCM та нейронний inference тут не запускалися. Результати інших наборів, remote owner workflow й усього продукту з цього PASS не виводяться.
