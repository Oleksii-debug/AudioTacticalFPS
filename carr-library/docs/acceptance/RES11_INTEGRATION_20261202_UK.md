# Приймання інтеграції RES-11 — 2 грудня 2026

**DONE — прийнято конкретну джерельну інтеграцію RES-11.** Усі 165 вибраних тестових файлів мають завершені докази на відповідній платформі: 4 230 різних випадків; окремо пройшли 73 додаткові регресії. Первісні FAIL/NOT_COMPLETED не переписані: їхні причини та завершальні прогони наведено окремо. [Машинний підсумок і 165 прив’язок](res11-20261202/acceptance-summary.json).

Це приймання коду пошуку, цитування, записника й бібліографії. Повний продукт, інсталяцію та ручну роботу з NVDA цей запис не приймає.

Runtime-коміт — f19b972746878af79184a3242572f88f0bf88fe3. Пізніші коміти 7ab01aac652c767e236032b3d463b6fa08798ab5, 29086d8dfe843700c9d7585d6036e5cc68370179 і 2b8a692a21c2128a5e187e46dc77e8cfd3c697ea змінюють лише п’ять тестових файлів. У цих трьох тестових завершеннях production-файли й канонічний runner лишилися тотожними f19. Незалежний огляд звірив 555 runtime/bootstrap/script/fixture-файлів із Git-об’єктами f19.

- Інтеграція: [PR #898](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/898).
- База: cd79a68cb738df8bef50d9c039be424cb25c9f7f; кваліфікований складений донор: 0260e38bb72e0ef4990559845e60bd711671ed50.
- Дерево кандидата: b69470f3035dce4581bb48e6c67a7beea9b6890c.
- Повна перевірювана матриця: [res11-final-provenance.json](res11-20261202/res11-final-provenance.json). Для кожного шляху наведено donor blob, candidate blob, exact/composed/missing, причину композиції та свіжість donor head.

## Що підтверджено

Перевірено 184 входжень шляхів у 41 PR (108 унікальних шляхів): 139 exact, 41 composed, 4 missing. Відмінні композиції стосуються 16 унікальних шляхів. Серед донорських змін відсутніх runtime-модулів, скриптів, тестів або фікстур немає. Два унікальні пропуски нижче є явними винятками, а не прихованим зарахуванням включення.

Матриця також окремо простежує чотири супровідні шляхи поза переліком 41 PR: metadata_preview.py, search_labels.py та його регресію взято точними blobs зі складеного донора 0260; test_notebook_search.py містить додані під час інтеграції реальні SQLite-регресії. Разом враховано всі 110 змінених шляхів кандидата відносно cd79.

Регресії #300 test_res11_export_roundtrip.py і test_res11_notebook_scope.py вже включено точними donor blobs. Старе твердження про відсутню фікстуру #300 більше не чинне.

Ключові композиції зберігають перевірки #300/#655/#856 у TopicTree; #315/#767 в експорті доказів; #430/#661 у Word wire-записах; #623/#637/#656/#783 у семантичному пошуку та tokenizer; #250/#569 в інтерфейсі пошуку. У notebook додатково збережено початковий об’єкт помилки SQLite progress callback, включно з KeyboardInterrupt/SystemExit. Подальші evaluator-версії та їхні регресії прив’язані до точних superseding donor blobs у JSON.

## Явні винятки

1. **#547 і #532:** .github/workflows/res11-source-qualification.yml не включено. Код діагностики prominence, калібрування, evaluator і синтетичні фікстури включено. Історичні варіанти workflow не переносяться в production-кандидат; окрема поточна Windows source-діагностика має власну ревізію та докази. Не позначати старий workflow як інтегрований.
2. **#430 і #495:** carr-library/docs/evidence/RES11_WORD_WIRE_GOLD_72e6a5c.md не скопійовано. Це історичний звіт про іншу ревізію, з fragment-based перевірками й власними NOT_RUN. Він лишається доступним у донорському коміті; його старі результати не стають результатами f19.

## Програмний обсяг донорських змін

Таблиця фіксує прийнятий програмний обсяг для закриття як включений через PR #898. Вона не стверджує окремого merge кожного донора. Для чотирьох PR винятки прямо зазначено. Матриця містить повторну перевірку всіх 41 головних комітів донорів; перед фактичним закриттям головні коміти звіряються ще раз.

| PR | Програмний обсяг | exact / composed / missing | Диспозиція |
|---|---|---:|---|
| [#888](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/888) | Бюджети передачі каталожних тем і видимість Unicode-керування | 2 / 0 / 0 | DONE |
| [#856](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/856) | Читання та перевірка збережених TopicTree-записів | 1 / 1 / 0 | DONE |
| [#821](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/821) | Бюджети тем/тегів літературної матриці та помилки SQLite | 2 / 0 / 0 | DONE |
| [#808](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/808) | Точні NFC-уривки, розріджене відображення і скасування | 2 / 0 / 0 | DONE |
| [#783](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/783) | Контракт tokenizer, точний CRLF і скасування | 2 / 0 / 0 | DONE |
| [#767](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/767) | Ідентичність, метадані та поля прямого експорту доказів | 1 / 1 / 0 | DONE |
| [#744](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/744) | Глибина залежностей BibTeX незалежно від порядку записів | 2 / 0 / 0 | DONE |
| [#737](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/737) | Скасування звітів каталогу та точний облік джерел | 2 / 0 / 0 | DONE |
| [#693](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/693) | Бюджети читання тем і тегів вибраного плану | 2 / 0 / 0 | DONE |
| [#661](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/661) | Перевірка повторного відкриття Word-метаданих до зміни документа | 1 / 1 / 0 | DONE |
| [#656](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/656) | Точні контракти токенів, масок і виходів моделі | 2 / 1 / 0 | DONE |
| [#655](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/655) | Бюджети SQL-читання записника та метаданих тем | 1 / 2 / 0 | DONE |
| [#637](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/637) | Узгодження receipts і точна ідентичність профілю виконання | 9 / 1 / 0 | DONE |
| [#623](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/623) | Ідентичність активних семантичних джерел до fallback | 1 / 1 / 0 | DONE |
| [#620](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/620) | Точний порядок документів у ranking receipts | 0 / 3 / 0 | DONE |
| [#578](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/578) | Узгоджений програмний стек пошуку й досліджень | 22 / 3 / 0 | DONE |
| [#569](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/569) | Розрізнення перевірки джерела, пошукової відповідності та фактів | 6 / 1 / 0 | DONE |
| [#556](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/556) | Окремі синтетичні осі теми й фактичної відповіді | 3 / 0 / 0 | DONE |
| [#547](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/547) | Діагностика prominence: код і фікстури | 5 / 2 / 1 | DONE — код/тести; workflow виключено |
| [#532](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/532) | Калібрування: код, розділені синтетичні набори й фікстури | 5 / 3 / 1 | DONE — код/тести; workflow виключено |
| [#517](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/517) | Виправлення evaluator, короткі test IDs і native RIS-контролі | 2 / 1 / 0 | DONE |
| [#505](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/505) | Узгодження семантичних меж активного snapshot | 2 / 1 / 0 | DONE |
| [#495](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/495) | Складання шести компонентів і model-free evaluation | 17 / 7 / 1 | DONE — код/тести; старий звіт виключено |
| [#478](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/478) | Ідентичність тематичного джерела, локатори й порожні сторінки | 2 / 0 / 0 | DONE |
| [#467](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/467) | Окреме вимірювання релевантності та точності джерела | 2 / 3 / 0 | DONE |
| [#445](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/445) | Межі тем і тегів дослідницької review-матриці | 3 / 0 / 0 | DONE |
| [#430](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/430) | Word wire-ідентичність і синтетичні багатомовні контроли | 3 / 1 / 1 | DONE — код/тести; старий звіт виключено |
| [#415](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/415) | Читання saved-search і скасування перед публікацією | 3 / 0 / 0 | DONE |
| [#398](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/398) | Прив’язка RIS до переглянутих байтів і однозначні RIS/CSL-поля | 4 / 2 / 0 | DONE |
| [#372](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/372) | Точність DOI та перевірка бібліографічних URL | 2 / 0 / 0 | DONE |
| [#366](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/366) | Спільне обмежене читання бібліографічних і CSL-файлів | 4 / 1 / 0 | DONE |
| [#353](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/353) | Ідентичність і геометрія історичних цитат | 3 / 0 / 0 | DONE |
| [#328](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/328) | Буквальний пошук після NUL, скасування та scope | 2 / 0 / 0 | DONE |
| [#315](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/315) | Типізовані експортні записи й безпечні локатори сторінок | 3 / 1 / 0 | DONE |
| [#300](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/300) | Scope свіжого notebook-вибору, Unicode та порожній пошук | 3 / 2 / 0 | DONE |
| [#287](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/287) | Бюджети cache, Unicode-локатори й числові embedding-входи | 2 / 0 / 0 | DONE |
| [#270](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/270) | Межі семантичних кандидатів і метадані локаторів | 1 / 1 / 0 | DONE |
| [#264](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/264) | SQLite-сумісні позиції курсора та Unicode-ідентичності | 3 / 0 / 0 | DONE |
| [#250](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/250) | Розширений пошук вибраної бібліотеки й курсори | 3 / 1 / 0 | DONE |
| [#241](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/241) | Однозначні CSL URL і непорожні автори | 2 / 0 / 0 | DONE |
| [#220](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/220) | Бюджети збережених цитат до передачі з SQLite | 2 / 0 / 0 | DONE |

## Виконані перевірки та точні межі

### Джерельний код

[Повний реєстр 165 файлів](res11-20261202/res11-f19-source-qualification.json) та [стислий журнал подій](res11-20261202/res11-f19-source-qualification-events.log) прив’язані до f19. На Linux 163 файли завершилися чисто: **4 215 різних PASS-випадків, жодного спостереженого падіння assertion**. Початковий суворий загальний результат збережено як FAIL: один файл потребував native wx, а другий зупинився через ліміт журналу. Ці результати не переписано заднім числом.

| Ділянка | Чисто завершені файли / вибрані | PASS-випадки |
|---|---:|---:|
| Каталог | 27 / 27 | 522 |
| Цитування | 27 / 27 | 732 |
| Пошук | 53 / 53 | 1 333 |
| Дослідницький записник | 13 / 14 | 705 |
| Читалка | 9 / 9 | 251 |
| Наскрізні сценарії | 19 / 20 | 195 |
| Контракти інтерфейсу | 14 / 14 | 454 |
| Приймання бібліографічних файлів | 1 / 1 | 23 |

У `test_saved_evidence_read_bounds.py` довгі автоматичні pytest IDs містили самі великі вхідні рядки та перевищували чинну межу stdout 16 MiB. Коміт 29086d8 додав сім коротких назв. Незалежне порівняння AST підтвердило незмінність усіх параметрів і тверджень; ліміт runner не змінювався. **8/8 PASS**, без пропусків, через той самий `scripts/ci_check.py`: [receipt](res11-20261202/res11-followup-evidence-ids-receipt.json), [журнал](res11-20261202/res11-followup-evidence-ids-public.log), [огляд](res11-20261202/res11-evidence-testids-independent-review.json).

`test_export_destination.py` на Linux має 0 зібраних випадків і 1 module skip через відсутній wx. Його сім нативних параметризованих випадків мають окремий Windows-прогін; їхній результат додається нижче, без заглушки wx або послаблення заборони пропусків.

### Додаткові регресії резервування й сумісності

Коміт 7ab01aa відновлює чинні контрольні сценарії з раніше наявного донора 0260 та посилює прив’язку дочірнього процесу до точного source-файла. **73 окремі випадки PASS:** 19 у резервуванні й конфігурації, 54 у відновленні збережених оригіналів. Production-код не змінювався.

Резервування перевіряється через актуальну функцію `publish_noreplace`; конкурентний файл зберігає свої байти. Конфігурації перевіряються у фактичному форматі обміну, включно зі старими сімома/дев’ятьма полями й явним автоматичним режимом. Відновлення оригіналів охоплює аварію до/після публікації, повтор, Unicode/CRLF/BOM, збереження вхідних байтів, конфлікт призначення та відсутність ремонту під час read-only читання. POSIX-перевірки прав каталогу стосуються Linux; повний Windows-прогін цих 54 випадків не заявляється.

[Зведення](res11-20261202/supplemental-tests.json), [JUnit 19](res11-20261202/backup-config-current-origin.xml), [JUnit 54](res11-20261202/retained-assets-current.xml), [незалежний огляд](res11-20261202/supplemental-tests-independent-review.json).

### Реальна локальна модель і релевантність

Точний пакет `Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q`, revision `faf4aa4225822f3bc6376869cb1164e8e3feedd0`, перевірено чинним seal/verify протоколом і дев’ятьма затвердженими хешами. Продуктовий профіль не змінено: CPU, два потоки ONNX, batch 16, similarity 0.25, без prominence або діагностичного threshold override.

Три справжні model/tokenizer suites дали 30/30 PASS; вони вже входять у 4 215 випадків вище. Окремі виконання evaluator на Linux і Windows повернули однакові порядки документів і всі нечасові метрики. На Windows повністю успішний [run 46778322622](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46778322622), diagnostic commit 83b268f, checkout f19. [Незалежний Windows-огляд](res11-20261202/windows-model-independent-review.json) та [повні звіти](res11-20261202/windows-model/report-identity-audit.json) збережено разом із Linux-доказами.

| Синтетичний набір | Позитивні запити | Recall@5 | MRR | Precision@5 | Негативні запити з результатами |
|---|---:|---:|---:|---:|---:|
| Gold, 24 документи | 18 | 1.0000 | 1.0000 | 0.6000 | 4 / 6 |
| Міжмовний holdout, тема, 27 документів | 18 | 0.9815 | 0.9722 | 0.5889 | 3 / 9 |
| Той самий holdout, наявність відповіді | 9 | 0.9444 | 0.8333 | 0.3778 | 12 / 18 |

На тематичній осі знайдено 53 із 54 релевантних входжень документів у перших п’яти місцях; це recall, а не частка безпомилкових запитів. Дві holdout-осі мають ті самі 27 запитів і однакові rankings, оцінені за різними мітками. У 12 answer-негативних випадках є дев’ять запитів із тематично корисними матеріалами без запитаної відповіді та три запити поза темами набору. Пошукову схожість не прирівняно до доведеного факту.

Усі повернуті семантичні уривки повторно звірено з синтетичними UTF-8 оригіналами, їхніми ідентифікаторами, редакціями, хешами, сторінками/локаторами, текстом, offsets і скопійованими цитатами: звітний semantic source PASS для 144 входжень gold та 173 у кожному holdout-виконанні. Це входження окремих виконань, не кількість незалежних джерел. Тематичний AND-пошук на цих наборах повернув 0 результатів; його source status і спільний `source_checks` збережено **NOT_EXERCISED**, а загальну кваліфікацію якості — **NOT_DECIDED**.

Максимальний зафіксований Linux child RSS — 973 204 KiB (950.39 MiB). Це найбільший накопичений high-water серед завершених дочірніх процесів, а не сума пам’яті чи окремий benchmark кожної осі. Попередні перервані/SIGKILL спроби не зараховано до PASS. Синтетичні набори не доводять якість на всіх реальних бібліотеках; native network egress і GPU не вимірювалися.

[Linux-огляд](res11-20261202/retrieval-independent-final-review.json), [receipt виконання](res11-20261202/retrieval-run-receipt.json), [метрики й межі](res11-20261202/retrieval-qualification-summary.json), [gold](res11-20261202/retrieval-gold.json), [topic](res11-20261202/retrieval-holdout-topic.json), [answer](res11-20261202/retrieval-holdout-answer.json), [парна звірка](res11-20261202/retrieval-paired-receipt-audit.json).

### Цитування Chicago та OCR

Незмінений Chicago processor пройшов точний сценарій preview → редагований DOCX → повторне читання, виключення приватної примітки, захист призначення й відмову при застарілих метаданих: 1/1 PASS за 20.14 с. Повний bibliography workbench — 37/37 PASS, Word bridge — 23/23 PASS; ці повні suites вже входять до загального Linux-реєстру. Довгу компіляцію стилю було діагностовано, жодного «виправлення зависання» чи збільшення production-бюджету не зроблено. [JUnit одиночного незалежного прогону](res11-20261202/res11-independent-chicago-workbench.xml).

Незмінений batch-OCR test body також успішно пройшов карантин, заборону неявного retry, явне підтвердження, resume, повторне відкриття та точне копіювання джерела за 5.086 с. Це окрема діагностика, не доданий JUnit PASS. Попереднє падіння після 60.216 с збережено; його точна причина UNCONFIRMED через відсутній початковий batch state. Нестача дискового резерву на тимчасовому томі лишається гіпотезою. Source, таймаути й резерви не змінювалися. [Публічний підсумок діагностики](res11-20261202/res11-ocr-batch-public.json) містить походження й хеші оригінальних локальних доказів; самі оригінальні файли до цього пакета не додано.

### Windows source-прогони

Початкова повна source-діагностика: [run 46774699729](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46774699729), checkout f19, 142 вибрані файли. [Зафіксований частковий результат](res11-20261202/original-windows-run-snapshot.json) містить лише чотири завершені файли / 120 випадків PASS та два ERROR-маркери одного oversized-XML параметра test_bad_xml; фінального traceback і підсумку немає. API на час snapshot показував in_progress. Це **NOT_COMPLETED**, не чистий або успішний Windows gate. Значення timeout у workflow не доводить причину фактичної зупинки. Пізніший measurement-крок цього workflow містить команду для raw intent fixture замість projection; на час snapshot цей крок не виконувався. Окремий виправлений model workflow вище вже успішно виконав усі три набори.

Додаткове test-only завершення 2b8a692 задає чотири короткі IDs для test_bad_xml: до цього oversized XML породжував nodeid понад 1 MiB. AST без єдиного доданого ids-keyword тотожний; payloads, порядок, assertions, runtime і runner незмінні. [Незалежна звірка](res11-20261202/res11-epub-testids-independent-review.json), [Linux receipt](res11-20261202/res11-epub-testids-linux-public-receipt.json) і [публічний журнал](res11-20261202/res11-epub-testids-linux-public.log): 13/13 PASS. Ці випадки вже входять до первісних 4 215; повтор не збільшує підсумок. Окремий [Windows EPUB run 46782459181](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46782459181), diagnostic commit 89604ae, checkout 2b8a692, завершився **13/13 PASS**, без failures або skips. [Artifact review](res11-20261202/res11-epub-native-artifact-review.json) і [публічний журнал](res11-20261202/res11-epub-native-public.log) зберігають точні hashes. Реальний pytest helper у Windows відхилив первісний nodeid довжиною 1 048 628 символів у setup і teardown з ValueError про ліміт 32 767 символів змінної середовища; короткий nodeid із 64 символів прийнято в обох фазах. Механізм відтворено нативно; за відсутності старого traceback це не перетворюється на твердження про встановлену повну причину старого job. Повторні 13 випадків не додаються до 4 230.

Окремий [native completion run 46780068606](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46780068606), diagnostic commit 6513d327, checkout 29086d8, повністю **PASS**: 34 випадки, 0 failures, 0 skips. Це 7 випадків справжнього wx-обробника, 8 випадків виправлених IDs, 5 резервування і 14 сумісності конфігурації. Підтверджено native wxPython 4.2.4, Windows CPython 3.11 x64, hash-locked базові залежності, чисті source-імпорти й рівно чотири test-only зміни від f19. Pytest 9.0.2 закріплено окремо; його транзитивні залежності не оголошуються окремим hash lock.

[Спостережені результати](res11-20261202/windows-native/observed-result.json), [джерельна прив’язка](res11-20261202/windows-native/source-runtime-proof.json), [повний стислий журнал](res11-20261202/windows-native/native-completion-tests.txt), [незалежний огляд](res11-20261202/windows-native-independent-review.json).

Підсумок первісної вибірки: **4 215 + 8 + 7 = 4 230 різних випадків у 165 файлах**. Native 34 містить повторні 8 і 19 випадків, тому не додається ще раз. Додаткові 73 регресії належать трьом іншим файлам; повторні Windows 19 також не додаються до них. Це складене джерельне приймання з явними платформами й тестовими ревізіями, а не твердження про один суцільний запуск або всі тести на кожній ОС.

## Межі прийняття

**Не прийнято як завершені:** повний продукт Resonance; ширший продуктовий обсяг RES-11 поза цією інтеграцією коду; ручна перевірка NVDA; робота з реальним Microsoft Word/Zotero; фінальне складання, інсталяція та випуск. Синтетичний retrieval gold не підтверджує якість на всіх реальних бібліотеках. Windows source-тести, навіть успішні, не замінюють ці окремі перевірки.

## Відтворення

У каталозі `carr-library` використовуйте наявний Python із відповідними залежностями. Точні списки файлів, команди, середовище, хеші та історію відновлення прогонів наведено в receipts. Джерельні перевірки виконуються через `python scripts/ci_check.py --jobs 2 <явні шляхи>`. Реальні model suites потребують затвердженого локального пакета й `CARR_TEST_MODEL_DIR`; сам пакет та ваги не додаються в Git.

Для holdout спочатку використовуйте `scripts/project_retrieval_intents.py --fixture tests/search/fixtures/res11_cross_language_holdout_uk_en_sk.json --axis topic|answer --output <новий файл>`, потім `scripts/evaluate_retrieval.py` та `scripts/verify_retrieval_receipt.py`. Не подавайте raw intent schema безпосередньо evaluator. Пропуски, порожні suites, XFAIL/XPASS і перевищення бюджетів не приймаються як успішний тест.


## Фактичне злиття та подальша інтеграція

PR #898 злито комітом `2488e9ffdd18bf476d99ffc4e865dd6bcda74c6c`, дерево `f45ac4b009a302739dd43e5a1753708c37df63e7`. Між перевіркою бази й merge робоча гілка отримала незалежний reader/audio-коміт `c4c53ded17a822b65a777a880f8b980758d104d4`. [Повна Git-object звірка](res13-ui-20261202/res11-actual-merge-provenance-review.json) підтвердила: усі **173 файли PR #898** мають точні mode/type/blob головного коміту `a8e247dfd14e4db6056e2f15a446989ce2de01b8`; шість reader/audio-файлів лежать поза цим набором і точно відповідають незалежному батьківському коміту. Втрат або прихованого переписування наших змін немає.

Наведені вище 4 230 випадків залишаються доказами своїх конкретних f19/test-only ревізій; вони не оголошуються одним повторним прогоном фактичного merge-дерева. Наступна [інтеграція локалізації #921](RES13_UI_COMPLETION_20261202_UK.md) має окремий source `3152272f3807c322695f36ca61f24bdd40e5284a`, 445 випадків на Linux і Windows та окремі native wx-перевірки. Їх не додають до старого підсумку через перетин вибірок.
