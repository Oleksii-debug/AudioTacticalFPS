# DONE: повторна інтеграційна перевірка кандидата 69a59b17

Перевірено новий кандидат після прийнятих змін SAPI4, пакування та обмежених аудіомаркерів у ci_check. Цей пакет містить фактичні нові результати; попередні результати c1d6 та adf9 не перейменовано і не використано як виконання нового коду.

## Ідентичність і результат

- Локальний перевірений коміт: `69a59b17c7b5432fa36cd7993031fcb7af5b19e4`.
- Опублікований коміт: `ef54d1258461b9fa88a46410e65a286e904c9617`.
- Однакове дерево обох комітів: `f964951ae4239c9dba8e2c06bf101c77223bcca0`.
- Source: 16/16 модулів, 2574 PASS, 0 FAIL, 0 SKIP, exit 0; 65.210739 с.
- Installed: ті самі 16/16 модулів, 2574 PASS, 0 FAIL, 0 SKIP, exit 0; 67.653508 с.
- Це 2574 унікальні перевірки, виконані у двох режимах. Усі 16 дочірніх installed-процесів перевірили походження 478 Python-файлів.
- Інвентар джерел до і після кожного виконання незмінний і дорівнює зафіксованому кандидату. Обидві копії інвентарю збігаються.

## Метод

Фактичні команди, середовище, окремі результати модулів та SHA256 джерел записані в `source-strict.json` і `installed-strict.json`. Використано штатний `scripts/ci_check.py`, `--jobs 1` і штатні бюджети; installed-виконання додатково мало `--installed`. Резерв диска 256 MiB не зменшували. Нове власне середовище, збірка, тимчасові файли та повні журнали розташовані під `/tmp/resonance-qualification-69a59b17-20261204`.

Залежності читалися з уже доступних середовищ. Для bibtexparser, pylatexenc і quickjs-ng створено вузький окремий каталог посилань тільки на потрібні пакети та їхні метадані. Старий каталог із встановленим застосунком не додано до sys.path. До встановлення carr_library і bootstrap були відсутні; після встановлення ізольована перевірка семи модулів підтвердила їхнє походження з нового середовища й рівність байтів джерелам. Завантажень і змін спільного test-env не було. Фактичний `pip check` завершився успішно.

## Перевірені модулі

| Модуль | Source PASS | Installed PASS |
| --- | ---: | ---: |
| `tests/audio/test_res08_declared_extent.py` | 40 | 40 |
| `tests/audio/test_res08_matroska_extent.py` | 54 | 54 |
| `tests/audio/test_res08_avi_extent.py` | 9 | 9 |
| `tests/audio/test_media_conversion.py` | 38 | 38 |
| `tests/audio/test_res08_mov_extent.py` | 168 | 168 |
| `tests/audio/test_res08_asf_extent.py` | 672 | 672 |
| `tests/reader/test_res02_capture_original.py` | 27 | 27 |
| `tests/citations/test_text_attestation.py` | 20 | 20 |
| `tests/citations/test_res10_attestation_cancellation.py` | 1403 | 1403 |
| `tests/reader/test_book_source.py` | 21 | 21 |
| `tests/reader/test_reading_desk.py` | 32 | 32 |
| `tests/reader/test_res02_desk_admission.py` | 23 | 23 |
| `tests/reader/test_res02_ordered_selection_snapshot.py` | 17 | 17 |
| `tests/conversion/test_publication_text_identity.py` | 12 | 12 |
| `tests/conversion/test_conversion.py` | 30 | 30 |
| `tests/conversion/test_reading_handoff.py` | 8 | 8 |

## Готовий wheel

Файл `universal_research_library-0.2.0.dev3-py3-none-any.whl` містить 550 файлів payload, з яких 478 — Python-файли. Новий приватний `reader/_capture_original.py` присутній. Відносно попереднього wheel adf9 додано SAPI4_ABI.md, audio/sapi4.py, audio/sapi4_worker.py та ui/sapi4_setup.py.

- Розмір: 2765969 байтів.
- SHA256: `db93c00eb5057ef64066bade699ea691d741fb9e60dfc8add706f1e17700b82b`.
- Збережена точна копія: `/workspace/scratch/65d05310cdc5/installed-69a59b17-qualification/dist/universal_research_library-0.2.0.dev3-py3-none-any.whl`.
- `wheel-source-verification.json`: штатний source_wheel перевірив збірку проти локального коміту 69a59b17.
- `published-wheel-source-verification.json`: той самий штатний перевіряльник перевірив уже збережений wheel проти фактично завантаженого опублікованого коміту ef54d125. Повторної збірки, встановлення або запуску тестів для цього не було.
- `wheel-preservation.json`: копіювання байт у байт та незмінні SHA256 обох історичних wheel c1d6 і adf9.

Поле `free_workspace_bytes_after` у первинному записі збірки вимірює файлову систему каталогу репозиторію; у цьому запуску репозиторій розміщений у `/tmp`.

## Журнали та межі підтвердження

Усі п'ять повних stdout-журналів збережено без втрат у `.gz`; перевірено відновлення точних байтів, довжину та SHA256. `compressed-log-verification.json` містить ці значення, `manifest.json` — інвентар компактного пакета. Відкриті журнали залишаються у тимчасовому каталозі; до Git призначені стиснені копії. Готовий wheel збережений окремо від доказового пакета.

Це фактична Linux-перевірка 16 модулів у source та installed режимах. Windows, кінцевий інсталятор, фізичне відтворення, NVDA та нейронний inference тут не запускалися. Окремі нові SAPI4-тести та весь bulk-набір із 6638 оголошених перевірок не запускалися цим агентом. Результати інших виконавців і віддалених native-gates не успадковуються з цих двох PASS.
