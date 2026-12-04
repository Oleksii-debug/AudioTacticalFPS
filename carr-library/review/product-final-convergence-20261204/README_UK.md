# Перевірений пакет після остаточного зведення джерел

**Прийнятий обсяг: Linux / CPython 3.11.18, ті самі 12 повних модулів із вихідного дерева та зі свіжовстановленого wheel.** В обох режимах фактично виконано **333 PASS + 26 subtests, 0 FAIL, 0 SKIP**. У цьому архіві немає результату фінального Windows producer, прийнятого CORE manifest M або виконання власницької моделі. `whole_product_final_acceptance` залишається `false`.

## Точні джерела

| Роль | Commit | Git tree |
| --- | --- | --- |
| Фактично перевірений локальний код | `076829e1e2823f850f6db593703f1897fa8b4764` | `8e37dcf94f9d47f77907deb134bff01e73db7e08` |
| Опублікований код з виправленням двох очікувань тесту runner | [`6403a458`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/6403a458f09ea13ffa014b695a0cc1d922e6d20c) | `bb32007fc479fd00ba7ba9fae5a3d3acc6def7a7` |
| Перший producer, відхилений до запуску jobs | [`bc07425f`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/bc07425f33c366f40dd63f84608cece7b10b961d) | `42872d957c80c3b5fb0d418746ef5ecba8a8ecd7` |
| Виправлений producer з окремими PowerShell-скриптами | [`2adac96b`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/2adac96b248a8069cb4827fdd2613ec084357b9d) | `e4db193eb3d8c0a979c71a80ddc9b4b9844a584a` |

Це різні Git trees. Порівняння звіряє **всі 566 production files** та **всі 15 входів кваліфікації**: 12 повних тестових модулів, `scripts/ci_check.py`, `packaging/source_wheel.py` і `pyproject.toml`. Їхні байти залишаються однаковими від фактичного прогону `076829e1` до виправленого producer. Зміни наступників обмежені явно переліченими control-файлами та `tests/packaging/test_ci_check.py`, який не входить до цих 12 модулів. Наявний `verify_application_wheel` окремо прийняв той самий wheel проти точних публічних Git-джерел. Нові дерева не позначаються повторним виконанням тестів.

## Що виконано

| Повний модуль | Source PASS | Installed PASS |
| --- | ---: | ---: |
| `tests/audio/test_res12_production_journal_failure.py` | 8 | 8 |
| `tests/audio/test_res12_production_stage_failure.py` | 11 | 11 |
| `tests/audio/test_production.py` | 32 | 32 |
| `tests/audio/test_production_integrity.py` | 10 | 10 |
| `tests/audio/test_res12_chunk_recovery.py` | 21 | 21 |
| `tests/audio/test_res12_media_recovery.py` | 3 | 3 |
| `tests/audio/test_music_directions.py` | 15 | 15 |
| `tests/ui/test_library_lifecycle.py` | 53 | 53 |
| `tests/ui/test_desktop_handlers.py` | 73 | 73 |
| `tests/ui/test_nvda_probe_contracts.py` | 68 | 68 |
| `tests/ui/test_res13_desktop_status_locale.py` | 23 | 23 |
| `tests/packaging/test_local_private_qualification.py` | 16 | 16 |
| **Разом у кожному режимі** | **333** | **333** |

По 26 успішних subtests наведено окремо від 333 parent tests. Два режими перевіряють ті самі випадки; їх не підсумовано як 666 різних функцій. Пропуски, очікувані падіння, неочікувані проходження та відкинуті випадки не прийняті. Наявний strict runner зберігає свою offline network policy. Реальний FFmpeg 7.1.5 виконувався в аудіотестах, його байти перевірено до й після.

Свіже ізольоване середовище спочатку не містило first-party application. Після встановлення wheel усі 12 дочірніх процесів strict runner звірили повний перелік **489 Python-файлів встановленого пакета**. Окремо всі **561 поставлених файлів** збіглися з wheel до й після тестів. Первинні команди, exit codes, версії залежностей та журнали збережено без переписування у групі `final12/` архіву.

## Відтворювана збірка та повний склад пакета

Дві незалежні локальні збірки з `setuptools==84.2.1`, `wheel==0.48.0`, `SOURCE_DATE_EPOCH=315532800`, без build isolation та без завантаження build dependencies створили побайтово однаковий wheel:

- Файл: `universal_research_library-0.2.0.dev3-py3-none-any.whl`.
- Розмір: **2 862 199 bytes**.
- SHA256: **`f9070ac7227377964cf4cf0ef3f02f2f1143c48e1feb58535a8a4594cb41b896`**.
- Git source inventory: **566 files / 491 Python**.
- Wheel та фактична інсталяція: **561 files / 489 Python**.

П'ять source-only винятків перелічено у `qualification.json` та повних inventories: три службові файли requirements/README і два Python-файли `bootstrap/semantic_compat`, що не поставляються як application payload. Невказаних виключень немає. Обидві первинні копії wheel включені до архіву разом з окремими build receipts.

## Виправлення, для яких збережено первинну відмову

**Named OpenVoice.** Після caller callbacks і після flush публікація перевіряє ідентичність фактичного raw/gain файла та native ChangeTime. Первинний Stop зберігається; сторонній файл призначення не видаляється. Cache discriminator змінено на v6. У `named-reexecution/` лежить нове виконання після перезапуску host: точний старий public source на тих самих 31 випадках дає **25 PASS / 6 FAIL**, виправлений — **31 PASS / 0 SKIP**. Linux-прогін виконує справжнє файлове I/O та моделює форму Windows stat; це не native Windows execution. Код адаптера та цей тест не змінені у поточному producer.

**PCM і походження spawned installed процесів.** У `affected-runtime/` збережено чотири повні модулі: 33 + 3 + 24 + 62 = **122 distinct parent tests PASS**, ще 68 subtests наведено окремо. Початкові дві відмови застарілих runner fixtures також збережені. Виправлено лише їхні очікування; production guards не послаблені.

**Невдалий producer.** API-оригінали для [run 47446464417](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47446464417) фіксують `bc07425f`, attempt 1, `completed/failure` та **0 jobs**. Цей запуск не є результатом Windows-тестів і не постачає прийнятого артефакту. Наступник виносить дві великі inline PowerShell-програми в окремі файли; незмінність application bytes перевірена окремою source binding.

## Передача великого оригінального інсталятора

У [receiver control `d2bd3b9e`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/d2bd3b9e9f8b3f5c533fa6821f2db26947e706e3), окремому наступнику того самого producer, реалізовано передачу архіву через до шести частин по **400 MiB**. Приймач спочатку вимагає власний успішний receipt і точні source/CORE/artifact/run pins. Splitter повторно звіряє утримуваний оригінал, receipt, збережені частини та завершальний manifest після flush; не замінює сторонні файли. Оригінал і чотири файли first-party handoff залишаються незмінними. Payload не розпаковується, не перебудовується й не запускається.

Два повні модулі дали **57 transport + 37 receiver = 94 PASS, 0 FAIL/SKIP**. Виконано справжній isolated CLI та реальне файлове I/O на явно синтетичних fixtures, включно з підмінами, обрізанням, symlinks, змінами після flush і межами частин. Цей результат приймає реалізацію транспорту. Actual CORE M і artifact pins залишалися `null`; фактична передача нового Windows-продукту цими тестами не зарахована.

## Виправлений Windows producer

Окремий незмінений [producer-control-evidence.zip](producer-control-evidence.zip) містить **66 members** — первинні control sources, фактичні portable preflight журнали й незалежні reviews. Його [метадані](producer-control-evidence.json) зв'язують локальний `769fad836e` з exact tree `e4db193eb3d8c0a979c71a80ddc9b4b9844a584a`, опублікованим як `2adac96b`. Усі member bytes звірено повторно; source review не є Windows execution.

[Producer admission](published-producer-admission-2adac.json) фіксує run **47448624967**, attempt 1, справжній Windows job у черзі; [completion admission](published-completion-admission-2adac.json) — run **47448711593**, attempt 1, два jobs у черзі. Свіжі API snapshots у `public-bindings/` зберігають producer `pending` та completion `queued`, без успішного conclusion. Ці snapshot-стани мають власний час спостереження і не замінюють майбутніх остаточних receipts.

[Незалежний combined review приймача](receiver-control-independent-review.json) звіряє всі вісім опублікованих control-файлів і первинний 94-case журнал. [Підготовка встановленого NVDA](nvda-preparation-binding.json) збережена окремим неактивним commit [7350eae2](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/7350eae2b976765316c8238fe491a200b841726f), прямим нащадком `2adac96b`. Її запуск утримується до успіху точного producer; actual Windows NVDA і ручне прослуховування залишаються `NOT_RUN`.

## Архів і незалежне звірення

[evidence-originals.tar.xz](evidence-originals.tar.xz) містить **61 первинний файл** і один створений `MANIFEST.json`. [originals-manifest.json](originals-manifest.json) перелічує точні назви, розміри та SHA256 кожного первинного файла; [archive.json](archive.json) містить розмір, SHA256 і Git blob SHA1 самого архіву. Після створення кожний member повторно прочитаний і побайтово зіставлений з оригіналом.

Склад первинних файлів: `final12/` — 32, `named-reexecution/` — 8, `affected-runtime/` — 5, `public-bindings/` — 11, `independent-review/` — 1, `receiver-control/` — 4. Два wheel — лише first-party application. Приватних source/helper files, токенів або third-party native binaries в архіві немає. Незалежний reviewer звірив усі 31 первинних qualification files, обидві збірки, повні source/wheel/installed inventories та обидва сирих журнали 333 PASS.

Раніші 23 повні модулі OpenVoice/publisher фактично дали 1341 PASS, а 17 модулів перекладу — 815 PASS. Їхні сирі журнали з `/dev/shm` були втрачені при перезапуску host до перенесення; у цьому архіві їх **немає**, broad rerun не виконано. Це історичні спостереження, які не включено до retained raw proof. Старі результати `1b00` та попередніх дерев не підміняють нову кваліфікацію `076829e1`.

Подальше фінальне приймання потребує фактичних Windows installed/native результатів, точного збереженого CORE M і завершених власницьких gates. Ці поля не заповнюються результатом Linux-кваліфікації або самим існуванням producer commit.
