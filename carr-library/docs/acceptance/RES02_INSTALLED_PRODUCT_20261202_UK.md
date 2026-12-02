# Резонанс: встановлений Windows-комплект, відновлення та остаточні регресії

Дата: 2 грудня 2026 року. Власник продукту: OLEKSII. Видавець у продукті: Sceneria Innovative Technologies.

**DONE — прийнято робочий приватний Windows-профіль на точному `a4c26768`. Фактичні встановлення, повний аудіопрогін, виправлення та переданий архів перевірені; код інтегровано через №991.** Історичні невдачі та межі кожного окремого профілю збережені.

Цей запис приймає конкретний установлюваний приватний профіль програми та виправлення, що пройшли його перевірки. Межі повного [ТЗ](../UNIVERSAL_SCOPE_V3_FINALIZATION.md), якості моделей, ручного NVDA і підпису видавця залишаються явними. Завершені вузькі роботи внесені в [реєстр DONE](../WORK_STATUS_UK.md).

## 1. Точна версія

| Ідентичність | Значення |
|---|---|
| Коміт фінального Windows-комплекту | `a4c26768438776d0bd01ed75efa249454dece504` |
| Повне Git-дерево | `c4c7e2565982c6510bf1deb1b9a06a67b92de01a` |
| Дерево продукту `carr-library` | `e5cbede2a9638358328db1e2dc920e5332cfdf26` |
| Дерево виробничого `src` | `c699668540e3f3e1a60c62c86cece437e71c066d` |
| Завершальний PR | [№991](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/991) |
| Прийнятий інтеграційний коміт | `da32023018261ef741fce65bbca4ad2a6b8fe393` |
| Початкове встановлене приймання | `c0759e30f018fadd64e82f1ef4ae1bd273bd3483`, дерево `6295d1edaf14f534810c622301011b0f4bdc43ef` |
| Виправлена службова перевірка й Windows continuation | `4b2ef85fc02a60503f5991ec2155f3071792010e`, дерево `bfa7d23e77d39517098ca8a57457350febc4beb2` |
| Попередня інтеграційна перевірка | [№922](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/922), закрито після включення його змін через №991; GitHub позначає `merged=true`, окремої merge-операції для №922 не виконувалося; історичні результати збережено |
| Завершений PR початкових виправлень | [№973](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/973), злитий у кваліфікаційну гілку |

Від c075 до 4b2 змінилися тільки службова Argos-утиліта, її тести й окремий Windows workflow; увесь продукт залишався однаковим. Від 4b2 до фінального комплекту змінилися рівно три шляхи: `audio/jobs.py`, одинадцять нових регресійних випадків в `test_publication_alias.py` та новий final-delivery workflow. Решта tracked-файлів, упаковка, залежності, SBOM, bootstrap і первинні workflow збережені.

Склад установленого Python payload визначено з `pyproject.toml`: 438 файлів, з них 423 у `src` і 15 у `bootstrap`. 437 runtime-файлів незмінні від 4b2; єдина виробнича корекція — `audio/jobs.py`. Підтвердження точних опублікованих байтів: [source identity](res02-installed-product-20261202/res02-final-delivery-published-source-identity.json). Пакет перебудовано із власного wheel фактичної нової Windows-кваліфікації; попередній c075 ZIP не перепозначається як виправлений.

## 2. Фінальний переданий комплект

| Переданий файл | Розмір | SHA-256 |
|---|---:|---|
| `Universal-Research-Library-Windows-a4c267684387.zip` | 451 450 914 байтів | `fd16dfb5e8e2103de3a284cfaf5233901b575f04099da8569b1eaec89d92621e` |
| `Resonance-START-HERE-UK-a4c26768.txt` | 9 623 байтів | `518e2cf79ae7332f1568d4d957b3de2c3ec9ae51aa555ec94416cc473a1de290` |

ZIP має 4 322 записи: 4 321 файл payload і точний кваліфікований manifest; сумарний розпакований обсяг — 529 370 102 байти. [Незалежна перевірка](res02-installed-product-20261202/root-a4c-delivery-verification.json) прочитала кожний запис, перевірила CRC, довжину й SHA-256, точне поєднання Application/Sources, відсутність зайвих, пропущених, повторних, symlink або небезпечних шляхів. Усі 438 Python-файлів власного wheel окремо збігаються з незмінними Git blobs a4c.

Власний wheel узято з фактичного Windows artifact `15573862307`, SHA-256 `0ac27de7228de9c2729dd5a2cb0aa3ecd5ca393f6c137f3ea8962cb3f35c8843`. Його SHA-256 — `0ed5d2d6b4117270f89ed778081415248349e14aa3444cf23d4b0bd405f72cda`; manifest — `cff175c6b87fb86cf67b1a7e5202d5b19f80a150fbbaa5fbcacc201ae1f27a23`. [Канонічний receipt](res02-installed-product-20261202/res02-a4c-canonical-delivery.json) і [single-ZIP receipt](res02-installed-product-20261202/res02-a4c-single-archive-verification.json) зберігають окремі hashes Application/Sources. Після локального перепакування нового Windows-виконання не було; передані байти тотожні байтам фактично перевіреного комплекту.

П'ять entrypoints та незмінні інструкції запуску, мови, клавіш і даних перевірено окремо: [root review](res02-installed-product-20261202/res02-a4c-guide-independent-review.json), [незалежний accessibility review](res02-installed-product-20261202/res02-a4c-guide-accessibility-review.json). Це документальна перевірка інструкції, не ручна NVDA-сесія.

Профіль містить власний Python, 55 закріплених залежностей, нативний Windows GUI-runtime, Tesseract та OCR-моделі української, англійської, словацької мов і орієнтації. Разом передаються ліцензійні матеріали та відповідні вихідні коди. Один ZIP поєднує канонічні Application і Sources, зберігаючи кожен кваліфікований файл.

Повністю розпакувати архів у нову папку, відкрити `Universal-Research-Library`, виконати `Install.cmd`, дочекатися `Installation complete`, а потім запустити `ResearchLibrary.cmd`. `CheckInstallation.cmd` виконує штатну діагностику. Українська інструкція містить клавіші, збереження даних, вибір мови інтерфейсу й порядок оновлення.

FFmpeg, MiniLM, нейронні голоси, ASR/LLM/музичні ваги й скомпільований EXE-launcher не входять у цей профіль. CMD-команди запускають установлену програму. `SetupLocalAudio.cmd` за явною локальною дією готує закріплений FFmpeg; він не запускається автоматично. Бібліотеки, дослівний пошук, читання, цитати, OCR і резервування працюють без нейронних ваг.

## 3. Виправлення продукту — DONE

### Збереження музичного результату без привласнення наявного файла

Повний c075 Windows-аудіопрогін виявив дві помилки у незмінних `first`/`second` hardlink-випадках `test_res05_receipt_guard.py`. Companion-файли потрапляли безпосередньо до `jobs.publish_noreplace`, тоді як WAV уже мав зовнішню перевірку зайнятого імені. Windows може повернути успіх для двох імен того самого файла. Через це відкат міг помилково вважати наявний companion своїм результатом.

Виправлено спільний publisher: наявний destination відхиляється під час початкового допуску та після останнього cancellation callback; перед повторним lookup заново звіряються обидва батьківські каталоги. Після native success перевірка відхиляє no-op лише тоді, коли source-ім’я все ще позначає початковий inode. Новий незалежний файл, створений під звільненим source-ім’ям після справжнього переміщення, не спричиняє помилкового відкату готового WAV. Нових unlink, FFI чи postcommit cancellation немає.

Нові моделі відтворили 9 FAIL/1 PASS на попередній реалізації; незалежний review додатково виявив і відтворив помилку з повторним створенням source-імені. Фінальні сім цільових модулів дали 224 PASS, 0 fail/error/skip, включно з усіма чотирма початковими hardlink-випадками й одинадцятьма новими. Точні blobs та результати: [commit proof](res02-installed-product-20261202/publication-alias-commit-proof.json), [independent review](res02-installed-product-20261202/publication-alias-final-independent-review.json).

На точному a4c п'ять isolated installed publication-модулів фактично дали 88 PASS, 0 fail/skip. Вони містять усі 26 receipt-guard випадків, включно з початковими hardlink-перевірками, та всі 11 нових alias-регресій. Повний наступний Windows-аудіонабір також підтвердив фактичні PASS усіх 17 початкових failures: 15 Argos і двох hardlink-випадків. [Фінальний аудіодоказ](res02-installed-product-20261202/res02-a4c-audio-final.json) зберігає кожний початковий ID і новий результат, без перейменування старого FAIL.

Обсяг корекції — наявні та видимі останньому callback aliases і native no-op. Усунення довільної зовнішньої same-inode гонки між фінальною перевіркою й source-removing rename не заявляється. Це виправлення не розширює стару модель захисту файлового простору.

### Точний MP3 на актуальному Windows FFmpeg

У FFmpeg 9.1 початковий skip 1105 семплів для MPEG-2/2.5 може розподілятися між пакетами по 576 семплів. MP3-muxer записував лише першу частину, утворюючи LAME delay 47 замість 576. Після декодування короткий результат мав 529 зайвих кадрів. Відтворення дефекту збережене окремо від виробничого приймання.

Новий обмежений helper `audio/mp3_gapless.py` обробляє лише власний щойно створений staging-результат енкодера. Він розпізнає точну форму Lavc/Lavf Xing, перевіряє заголовок, розмір, кількість кадрів, padding, частоту, канали та CRC. Змінюються три байти delay/padding і два байти CRC. MPEG-1 і імпортовані MP3 залишаються поза цим перетворенням. Оригінальні WAV не змінюються.

Helper застосований у студійному транскодуванні, медіаконвертері та EPUB/DAISY-публікації до вимірювання, хешування й атомарного оприлюднення. Перевірка ідентичності, єдиного посилання, нативного часу зміни та остання перевірка скасування збережені. Кеш завершеного низькочастотного MP3 має нову версію; кеш незмінених голосових фрагментів збережений. Межа фактичного декодування в 46 кадрів не послаблювалася.

Фінальний локальний набір: 39 PASS, 0 fail/skip. Ранній обов'язковий Windows-етап на c0759 має 720 PASS у трьох повних модулях, 0 fail/skip; він відокремлений від широкого набору. Окремий діагностичний Windows-прогін мав 12 відтворених низькочастотних розбіжностей, 12 точних виправлених результатів, шість незмінених MPEG-1-контролів та 18 незмінених WAV. Діагностика не підміняє приймання кінцевого коду.

### Windows-встановлення, метадані та завершення операцій

Спільний стан базового й академічного діалогів метаданих ініціалізується однаково. Реальне створення академічного діалогу зберігає потрібний життєвий цикл Save й локалізатор.

Неповні Windows-метадані блокування `(st_dev, st_ino, st_nlink) == (0, 0, 0)` повторно перевіряються через захищений дескриптор `FILE_READ_ATTRIBUTES` та `fstat`. Перевірки звичайного файла, reparse-переходу й єдиного посилання залишаються обов'язковими. Дескриптор закривається у `finally`.

Неприпустимі Unicode-імена книжкового експорту тепер дають явну передбачувану помилку `ValueError`; припустимі імена й правила обробки не змінено. У перевірці встановленого Argos свіжий `path.lstat()` замінює неповний Windows `DirEntry.stat`, зберігаючи всі перевірки файлів і архіву.

## 4. Відновлення перевірок без послаблення контрактів — DONE

Фікстури відтворюють справжню поведінку Windows: коли програма утримує файл, ОС відмовляє в сторонній зміні. Тест перевіряє відмову, незмінні шлях і байти, відсутність хибного завершення та можливість запису після звільнення власника. POSIX-сценарії фактичної підміни залишені для POSIX. Дві перевірки відновленого mtime не заявляються виконаними у Windows; їхній повний виконаний доказ — Linux.

Довгі параметризовані дані збережено, але ідентифікатори тестів скорочено. Колектор перевіряє справжній Windows-ліміт змінної оточення в UTF-16, враховуючи ім'я, teardown-суфікс і NUL. Історичний c075 повний широкий вибір зібрав і завершив 14 025 випадків; найбільший повний запис `PYTEST_CURRENT_TEST=…` разом із NUL має 8 614 кодових одиниць UTF-16 (саме значення — 8 594), жодного перевищення. Колекція не заявляється виконанням тестів.

Фікстури provider transport отримали справжній `email.message.Message` з коректним `Content-Length`; TLS, строки, cleanup і негативні перевірки збережені. Всі 13 цільових випадків пройшли після виправлення.

Пакувальні фікстури узгоджені з чинним install.lock, канонічним іменем власного wheel та прийнятими 18/55 компонентами. Обидва актуальні SBOM й lock-файли не змінені. Відтворений ізольований набір: до виправлення 14 FAIL/32 PASS; після — 44 PASS і шість subtests, без fail/skip.

Колишній один offline child для всього assistant-набору замінено 99 окремими керованими children. Ті самі 11 модулів, що використовують loopback, отримують лише числовий loopback; решта працюють offline. На кожен child діють чинні 600 секунд, межі логів і завершення власних процесів. Попередні JSON/JUnit видаляються до запуску, тому старий PASS не може зарахуватися новому процесу без результату.

Рівно 55 перевірених platform-specific IDs відокремлено від Windows; відсутній, зайвий, повторний або чужий ID є помилкою. Повні п'ять відповідних модулів обов'язково виконуються в Linux: 699 PASS, 0 skip/deselect; всі 55 IDs є у фактичному JUnit. Policy має 26 PASS. Інші 238 аргументів вибору колишнього загального Windows-списку та їхній порядок збережені: 237 шляхів до Python-файлів і каталог `tests/language_qualification`. Число аргументів не видається за число виконаних модулів.

Сумарний строгий аудіоетап збільшено з 10 до 15 хвилин після виміряного перевищення часу; переліки 81 модулю, 600-секундні межі children та всі assertions залишені. На c0759 цей етап фактично завершився за 519 секунд. Загальний job має 90 хвилин, щоб початковий повний широкий набір міг завершитися; вибір не звужено. Діагностичні CASE_START/CASE_END містять обмежені ідентифікатори, а справжній exit code pytest збережений.

### Цілісність мовних архівів між фазами службової перевірки

Початковий c075 загальний Windows-job `143201965825` пройшов Actions 1–41, але в Actions 42 виявив 15 помилок `restore_mtime` в окремій утиліті `scripts/res09_argos_installed_evidence.py`. Фактичний assistant-набір мав 99 модулів, 4 220 collected, 4 165 selected: 4 150 PASS, 15 FAIL, 0 error/skip, окремо 55 погоджених platform deselections. Policy мав 26 PASS. Actions 43–47 у цьому job залишилися NOT_RUN.

Між фазами читання архівів і дерев утиліта порівнювала лише stat-метадані. Windows CPython 3.11 показує в `ctime` час створення, тому інші байти тієї самої довжини з повернутим `mtime` могли не змінити цей набір метаданих. Власна SHA-перевірка `inspect_archive` захищала його читання, але не охоплювала проміжки після закриття дескриптора.

Тепер утиліта фіксує обмежені SHA-256 і довжину обох архівів до першої інспекції, звіряє її receipts та повторно читає байти перед спільним звітом. Усі попередні path/fstat/identity/size/MAX guards збережені. Незалежний review схвалив точний двофайловий commit `10ea9a438899f3817869bec99e35854bac36d5bb`: 50 доданих і три видалені рядки. Початкові тестові байти залишені незмінним префіксом.

Шістнадцять нових контрольованих creation-time випадків відтворили фактичні Windows 15 FAIL/один PASS до виправлення й дали 16 PASS після. Два повні локальні модулі мають 601 PASS, 0 fail/skip. Жодного нового виключення не додано. Утиліта й тести не входять у wheel; `src`, `bootstrap`, `packaging`, pyproject, залежності й усі інші tracked-файли залишилися тотожними c075.

На опублікованому `4b2ef85` додано лише цю двофайлову зміну та `.github/workflows/res02-final-native.yml`. [Run 46810682727](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46810682727) перевіряє c075 ancestor, рівно три змінені шляхи, точні дерева, 438 Python-файлів, 99 assistant-модулів і шість lock/SBOM/Python inputs. Далі він виконує всі початкові Actions 42–48 з дослівно збереженими командами, лімітами й 238 integrated-аргументами. Потрібні setup-кроки збережені. Тотожність цілих заново зібраних wheel між різними запусками не заявляється; доставлений c075 wheel і ZIP залишаються окремими незмінними файлами.

Windows continuation `46810682727`, job `143219811756`, фактично завершився `SUCCESS` на точному 4b2. [Кінцевий assistant proof](res02-installed-product-20261202/res02-final-native-assistant-proof.json) підтверджує 99 модулів, 4 236 collected, 55 точних погоджених deselections і 4 181 PASS; окрема policy має 26 PASS. Усі 15 початкових Argos failure IDs є фактичними PASS у фінальному XML, що звірено [незалежно](res02-installed-product-20261202/res02-argos-15-final-native-match.json).

Початкові 238 integrated selections виконані без звуження: 5 886 PASS, 0 fail/error/skip. Повний installed набір має 5 056 унікальних PASS, 0 fail/error/skip; terminal зберіг `5056 passed in 2606.52s`. XML aggregate `tests=5081` має 25 додаткових статистичних одиниць, які не зараховуються як унікальні випадки. Окремо завершено п'ять embedded fixtures, 40 installed numeric-loopback випадків і 383 installed encrypted-transfer випадки; для останніх рівно 15 погоджених POSIX IDs явно не вибрані. Частково перекривні набори не підсумовано.

У фактичному повному профілі були MiniLM, OCR, приватний native runtime та FFmpeg. Його власний wheel `83841570cb9b2a03917115d554ad8977306f944ea345ecfce999c8e71e7f332b` незалежно звірено з Git 4b2: 509 payload-файлів і 438 runtime Python-файлів. Встановлення та наступні installed workflows виконані з outbound blocking восьми програм у трьох Windows Firewall profiles. Це контроль виконання із заблокованим вихідним доступом; окремий native network trace не виконувався.

Стандартний Inno setup має 898 549 636 байтів, SHA-256 `08c72f40de9a9cc1aa32c4a63b73133112346cf19e9429182cfa177cc84c7f05`; його full-bundle manifest — `7b2b590c5e3b31ed692ba0a714f38c9cb26f979fa891f2a179270171fee120cb`. Фактичні install, offline bootstrap, Start-menu/Repair/Uninstall registration, відмова при конфлікті нового shortcut, launcher lease, збереження активної роботи, збереження сторонніх і змінених файлів під час Repair, Uninstall та байтів заповненої бібліотеки мають PASS. Початковий build receipt лишається `BUILT_NOT_INSTALLED`; наступний lifecycle receipt містить результат реального виконання. EXE був на CI runner і не передається як частина a4c OCR ZIP.

[Повний tail proof](res02-installed-product-20261202/res02-final-native-tail-proof.json) містить 37 структурованих runtime/native звітів: 36 PASS і один physical playback `UNAVAILABLE`, бо Windows не мала пристрою виведення. Це не pytest skip і не успішне фізичне прослуховування. Language matrix містить 135 entries та дев'ять доступних voices, але `qualified_languages=0` і `speech_synthesis=NOT_RUN`; нативні translation controls використовують synthetic responses, без кваліфікації реальних моделей. Інші окремі NOT_RUN/NOT_CLAIMED залишені у первинних звітах.

Оригінальний artifact `15575672619`: 3 038 599 байтів, SHA-256 `c2dd3d66076d734c317cc0a08a75964c1a3e044e3b0141dacbe0330427fffc74`. [Незалежний root review](res02-installed-product-20261202/root-4b2-native-tail-independent-review.json) підтвердив 438 Git identities, 5 056 унікальних installed-випадків і прив'язку реального setup lifecycle до точного manifest. Текстові 302 первинні members та супровідні докази збережені окремим архівом без старого application wheel. Цей повний 4b2 профіль залишається за своєю ревізією; переданий a4c профіль має власні wheel, manifest та нативне приймання.

## 5. Фактично встановлений фінальний Windows-профіль

[Фінальний Windows run 46816627537](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46816627537), private job `143239755133`, завершився `SUCCESS` на точному a4c. Усі сім кваліфікаційних етапів мають `PASS`: встановлення offline, виробничі нативні перевірки, передані launchers, installed desktop, installed contracts, native OCR controls та цілісність установленого payload.

Десять isolated installed модулів дали 336 PASS, 0 fail/error/skip; кожен child підтвердив 438 Python identities. Додатково виконано вісім installed desktop перевірок з 259 installed modules, 26 native OCR перевірок та чотири справжні launcher cases для незавершеного й завершеного встановлення. Receipt прив'язаний до нового manifest і власного Windows wheel. [Повний доказ](res02-installed-product-20261202/res02-product-a4c26768-private.json) зберігає job metadata, початковий нативний receipt, перелік модулів та всі hashes. Ручне NVDA й підпис видавця мають `NOT_RUN`.

Початковий [c075 private run 46805378005](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378005) також пройшов сім умов, 336 installed-тестів, 8 desktop, 26 OCR та 4 launcher-перевірки. Його [receipt](res02-installed-product-20261202/res02-product-c0759e30-private.json) і [незалежна перевірка старого ZIP](res02-installed-product-20261202/root-c075-delivery-verification.json) зберігають c075 ідентичності. Поточний виправлений продукт має окремі фактичні wheel/manifest/ZIP та результати.

### Кероване оновлення A→B на фактичних 665acf2/c075 — DONE

[Managed update run 46805378046](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378046), job `143201965209`: `SUCCESS`. Вісім строгих source-модулів дали 260 PASS, 0 fail/skip. Реальні Inno-встановлення, Windows-реєстрація, vault, виключення паралельного запуску, відкат повного wrapper, резервування й відновлення, A→B update, Repair, Uninstall та збереження тестового оригіналу мають окремі `PASS` у фінальному нативному receipt.

A зібраний із незмінного `665acf2c1fdb5a30a05ef31c482eb02dcaf1e141`, версія `0.2.0.dev1`: 17 закріплених core-залежностей і власний wheel, 18 wheels загалом. B зібраний із c0759, версія `0.2.0.dev3`: 18 залежностей і власний wheel, 19 wheels загалом. Додатковий OCR-профіль із 55 залежностями є окремим комплектом.

| Фактично перевірений setup | Розмір, байтів | SHA-256 |
|---|---:|---|
| A | 76 504 413 | `ba1e60d940c6592f9d4a1e21dde045c41da57d3f8176002d2c1a32845d91c55f` |
| B | 77 576 879 | `7b10dfec69a97a264af54eac90516f7a9f04e04e1d582f8feb1e97c60fb89edf` |

Маніфести повних core-bundles: A — `8d1f3010081c5e50eee990e236ecf55713a7600a6685bb0b3b3f1b85b43233b8`; B — `938dcf3db44d5caf1adbede80cb1727a199c9e5e1609df83daf09f226eeee0ca`. Фінальний `native/managed-update.json`, SHA-256 `e41e597c2df4f2c54673ccda398f14bae944587149ab8c002ab9b62f428be2e7`, має `PASS` і прив'язаний до обох точних setup SHA. Початкові build-receipts залишають свій історичний стан `BUILT_NOT_INSTALLED`; виконання підтверджує наступний нативний receipt.

Artifact `15569800581`: 85 446 байтів, SHA-256 `18d513bcf7b24f338efd14fd9b23d93ad05aa1bb13f3f4f30f847bb3cc9a95a0`. Він містить текстові, JSON- та probe-source докази. Перевірені EXE були на Windows-runner і не входять до завантаженого артефакта чи переданого OCR ZIP. Production publisher — `NOT_CONFIGURED`, Authenticode — `NOT_CLAIMED`, NVDA — `NOT_RUN`.

[Sync run 46805378042](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378042), job `143201965673`, завершився SUCCESS. Source JUnit: 614 PASS, 0 fail/skip, 15 явно не вибраних POSIX-випадків із 629 зібраних. Окремі strict source та isolated installed набори: по сім модулів / 218 PASS; installed snapshot: 383 PASS і ті самі 15 явно не вибраних випадків із 398. Усі strict installed children звірили 438 Python-файлів. Нативні encrypted publish/restore/cancel/close мають 44 PASS, incremental backup/restore — сім PASS. Повторні набори не додаються як різні функції. Artifact `15569146478`: 27 382 байти, SHA-256 `82da0e1196f0217287011fe59996291bd79d23851e03e7e219d763b0a9a15d7e`; raw log SHA-256 `3d19d20dc200e924cb9127a23ba1c780a19f09cd4e3483d32bec41be1ccb725c`.

Початковий main job на c075 залишився FAIL у службовому Argos-наборі. Решту початкових Windows gates фактично завершено окремо на 4b2; наведені вище receipts зберігають його точну ревізію, без перепозначення початкової невдачі.

## 6. Початкові узгоджені перевірки c0759 — DONE у точних наведених обсягах

| Обсяг | Фактичний результат | Прогін |
|---|---|---|
| Portable Linux | 185 модулів / 4 276 PASS; окремо loopback 55, policy 26, mixed 699; 0 fail/skip/deselect у відповідних наборах | [46805378031](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378031), job `143201965680` |
| V3 Linux та Windows | На кожній ОС: source 23 модулі / 522 PASS; installed 22 / 473; loopback 2 / 55. Усі 24 installed children підтвердили 438 Python-файлів | [46805378128](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378128) |
| Читалка | 40 модулів / 1 496 PASS; нативні SAPI/читання 31, оформлення 64, підготовка мовлення 48. Фактичний Flite end-to-end входить у 1 496 | [46805382898](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805382898) |
| Студія, DSP, конвертер | 21 модуль / 1 725 PASS: converter 553, DSP 889, studio 283; нативні кліпи 29 та ефекти 152 | [46805382890](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805382890) |
| OCR, імпорт і відновлення | Source 16 модулів / 1 380 PASS; installed 12 / 476; нативні source/installed 28/26 | [46805377992](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805377992) |
| Бібліографія | 27 модулів / 1 062 PASS; 108 нативних перевірок стилів, експорту, clipboard і клавіатури | [46805377998](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805377998) |
| Переклад, Windows та Linux | На кожній ОС 24 модулі / 641 PASS, окремо 10 source CLI. Один installed-origin випадок належить іншому installed-контексту | [46805382945](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805382945) |
| Отримання джерел, Windows та Linux | На кожній ОС 14 модулів / 433 PASS і дев'ять наскрізних self-test сценаріїв | [46805382945](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805382945) |
| EPUB та DAISY | 13 source і 13 installed PASS. Три EPUB 3.3: EPUBCheck 5.3.0 без fatal/error/warning/usage; три DAISY-публікації, по чотири DTD-документи; некоректні контрольні файли відхилені | [46805378017](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378017) |
| Клієнт довіри | Linux 225 PASS; Windows 225 плюс один фактичний vault; десять нативних перевірок. Production authority `NOT_CONFIGURED` | [46805378025](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378025) |
| Клавіатурне керування — source та installed | 10 source-модулів / 302 PASS; окремо два source та 12 installed нативних звітів. Keymap, Save All, drafts, progress, history, transcription й діалоги мають власні числа та межі | [46805378031](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378031), job `143201965338` |

У всіх наведених суворих наборах 0 fail/skip. Результати різних ОС, source/installed-контекстів і повторних прогонів перекриваються; вони не додаються в загальне число унікальних тестів чи функцій. Root незалежно перевірив 11 відповідних artifact ZIP, внутрішні коміти, 71 зафіксовану ідентичність модулів і фактичні підсумки. Оригінальні NOT_RUN/NOT_CLAIMED у нативних звітах збережені.

### Повторні перевірки кінцевого продукту

На точному a4c повторно завершилися всі шість source-jobs трьох первинних workflow:

| Обсяг | Фактичний результат | Прогін |
|---|---|---|
| Reader, Windows | 40 модулів / 1 496 PASS; native 31/64/48; фактичний Flite E2E та SAPI PCM | [46816633785](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46816633785) |
| Studio, Windows | 21 модуль / 1 725 PASS; native clips 29, effects 152 | [46816633801](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46816633801) |
| Translation, Linux і Windows | На кожній ОС 24 модулі / 641 PASS; окремо 10 source CLI випадків | [46816633905](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46816633905) |
| Acquisition/sync, Linux і Windows | На кожній ОС 14 модулів / 433 PASS; дев'ять фактичних self-test сценаріїв | [46816633905](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46816633905) |

У strict-наборах 0 failure/error/skip/XFAIL/XPASS. [Незалежний review шести artifact ZIP](res02-installed-product-20261202/root-a4c-current-source-workflows.json) звірив API hashes й розміри, внутрішні коміти, повні workflow-списки, reader dependency lock і 40 фактично збережених imported-module SHA з raw Git: reader 12 та чотири source-runtime jobs по сім. Studio зберіг commit і native source-origin assertions, але окремого imported-module SHA manifest не має; сильніша ідентичність не заявляється.

Ці шість jobs залишаються source-перевірками. Окремий installed-origin translation node має `NOT_RUN`. Фізичне прослуховування, NVDA й якість реальних translator/model weights ними не закриваються. Перекривні числа не додаються в один показник унікальних тестів.

[Фінальний a4c audio run 46816627537](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46816627537), job `143239755424`, завершився `SUCCESS`. Фактична колекція та завершені JUnit records містять рівно 14 052 унікальні випадки: 13 499 PASS, 553 SKIP, 0 FAIL/ERROR/XFAIL/XPASS і 0 deselected. Окремі 34 успішні subtests пояснюють XML aggregate `tests=14086`; вони не додаються як нові унікальні випадки. Збережені останні `CASE_START 14052` / `CASE_END 14052`, справжній exit code 0 та повний bounded terminal summary за 3 149,36 с. Після broad-набору фактично пройшла самоперевірка встановленої бібліотеки.

Усі 17 початкових failure IDs мають новий фактичний PASS. Усі 553 skip identities та їхні причини залишилися тотожними c075: 538 platform/filesystem, три явні native qualifications NOT_RUN, два FluidSynth/SoundFont fixtures, один відсутній output device і дев'ять через відсутній необов'язковий тестовий mido. Нових skips або deselections не додано. Terminal також має чотири warnings; їхні тексти не вдалося отримати через `Transport closed` повного log endpoint. Їхня причина не вгадується; warning-free результат не заявляється.

Окремі строгі етапи цього ж a4c run: installed publication — п'ять модулів / 88 PASS; реальні MP3 boundaries — три / 720 PASS; recording/state/native-control contracts — 81 / 1 664 PASS; installed backup receipt — 30 PASS; фактичний numeric-loopback translation HTTP — 40 PASS. У кожному наборі 0 fail/skip. Ці повтори не підсумовуються з broad кількістю.

Інші 19 унікальних native receipts мають PASS у власному обсязі; фізичний playback — `UNAVAILABLE`. JSON/TXT дублікати одного receipt не рахуються окремими виконаннями. Ручне NVDA, фізичне прослуховування та реальна якість моделей залишають свої явні межі.

Artifact `15577915807`: 252 463 байти, SHA-256 `f7c2e5b9a2bacf9dfea5fd3a347f12fd192e6e038d14ad289bbbefe73c079cc1`. JUnit SHA-256 — `a33687c4f92acb4558a5e5c525420e4b8b464dba5f086fd56e2d00e321d6701d`. [Повний фінальний receipt](res02-installed-product-20261202/res02-a4c-audio-final.json) містить узгоджені collection/terminal/XML counts, фактичні native обмеження та незалежне зіставлення всіх 438 runtime SHA з незмінними Git bytes a4c.

Історичний [c075 audio run 46805378053](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805378053), job `143201965505`, фактично завершив усі 14 025 унікальних випадків: 17 FAIL, 0 ERROR, 553 SKIP, 0 XFAIL, 13 455 JUnit records без failure/error/skip. Відокремлення звичайного PASS від non-strict XPASS не зберігалося в XML, а отримання повного terminal log тричі не вдалося; тому точний plain-PASS/XPASS розподіл не вигадується. Статистика XML 14 059 враховує додаткові 34 успішні subtest-звіти восьми батьківських випадків.

553 skips: 538 platform/filesystem, три явні native qualification NOT_RUN, два через відсутній FluidSynth/SoundFont fixture, один через відсутній output device, дев’ять через відсутній необов’язковий тестовий parser mido. Окремі strict gates цього run: MP3 720, recording 81 модуль/1 664, installed backup receipt 30, actual numeric-loopback HTTP 40 — усі PASS. Ці повтори не додаються до broad кількості. [Повний c075 receipt](res02-installed-product-20261202/res02-c075-audio-final.json) зберігає точні failure/skip identities та первинні native statuses.

## 7. Великі бібліотеки й точне походження вимірювань — DONE

[Capacity run 46792040593](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46792040593) фактично завершився на `002bc631b79bc6218c578ad1724609769687de49`: контракти та всі три корпуси — 1 000, 10 000 і 50 000 книжок — SUCCESS. Ці виконання залишаються за своїм комітом.

Найбільший корпус має 50 000 різних оригіналів і 1 000 000 фрагментів. Пошук повернув рівно 50 000 очікуваних результатів через 2 001 сторінку; p50 сторінки — 0,812 с, p95 — 0,881 с. Повна резервна копія містила 50 033 файли, 1 188 189 147 логічних байтів. Після видалення початкової бібліотеки відновлення в інший шлях перевірило кожен файл маніфесту й упорядковану ідентичність каталогу.

Створення контрольного корпусу не видається за швидкість звичайного імпорту. Окремі 12 фактичних публічних імпортів мали медіану 21,783 с. Загальна тривалість 50k-вимірювання — 2 836,147 с. Запуск свіжого процесу на відновлених даних мав медіану 10,964 с; це не холодний запуск після очищення кешу ОС.

Для фінального a4c заново звірено всі десять виміряних installed-модулів та harness із кожного корпусного receipt: усі їхні SHA-256 збігаються з фактичними 002 вимірюваннями та незмінними Git blobs. [Окремий `PASS_SCOPED_SOURCE_IDENTITY`](res02-installed-product-20261202/capacity-a4c-source-reuse-proof.json) підтверджує тільки цей перелік. Загальне дерево `src` і частина залежного аудіокоду змінилися; повна тотожність пакета чи всіх транзитивних залежностей не заявляється. Нового 50k-виконання на a4c немає.

Шість попередніх large-source прогонів на `3cf61ec5` також залишені за своєю ревізією: Linux/Windows 257 MiB TXT + 129 MiB PDF, 513 MiB черга та фактичні 2 GiB TXT + 2 GiB PDF. Їхні ZIP, коміти й результати перевірені, але receipts не містять production-module/harness hashes. Тому вони не оголошуються новою large-source-кваліфікацією c0759 чи a4c.

## 8. Збережена історія невдач

Перший final-delivery workflow на `63be518` зупинився в source guard до встановлення й будь-яких product-тестів: він рахував 423 `src`-файли, але очікував 438 declared runtime-файлів із bootstrap. Guard виправлено відповідно до незміненого `pyproject.toml`; фактично звірено всі 438 raw Git blobs, 423+15. Жодного файла, тесту або assertion не вилучено. Первинний [FAIL receipt](res02-installed-product-20261202/res02-63be-audio-source-guard.json) та [незалежний review корекції](res02-installed-product-20261202/res02-final-delivery-guard-correction-independent-review.json) збережені. Підсумок нового довгого pytest тепер додатково зберігається в межах 4 096 символів разом зі справжнім exit code; початкові argv, CASE markers, вибір і таймаути збережені.

Початковий широкий `002bc631` аудіопрогін був перерваний 40-хвилинною межею. Його частковий JUnit мав 183 failure і чотири error; це не повний виконаний набір. Виявлені MP3, Argos, Windows ownership, Unicode, receipt та наддовгі IDs отримали окремі виправлення й докази.

Аудіопрогін `584b65e5` завершив 80 із 81 strict-модулів, 1 649 PASS, перш ніж вичерпався старий десятихвилинний сумарний ліміт. Останній модуль не завершений, широкий етап не виконувався. Цей результат залишається FAIL.

Загальний Windows `584b65e5` зберіг 238 завершених JUnit-звітів із 5 867 PASS і 19 FAIL; окремий старий assistant-child перевищив 600 секунд. Його часткові raw результати 3 697 PASS, 225 FAIL, 27 ERROR і 39 SKIP не додаються до JUnit-підсумку. Наступні MiniLM, launcher, повний installed bundle та setup-етапи тоді були NOT_RUN.

Невиконаний хвіст початкового широкого вибору перевірено окремо на незмінному `be50ca1`: 2 448 точно зіставлених випадків, 2 432 PASS, 13 SKIP і три відомі provider-fixture FAIL. Три помилки усунено у поточних 13 PASS. Дев'ять із 13 skips залежали від відсутнього тестового mido; вони окремо пройшли в ізольованому локальному середовищі. Це не новий Windows-доказ і не зміна product lock. Чотири інші skips стосувалися Windows-only сценаріїв у Linux.

Тимчасове переривання локального executor не було зараховане як успішне виконання незавершених тестів. Після відновлення середовища дані відновлено з перевірених незмінних Git blobs; кінцеві необхідні локальні набори фактично завершені. Попередні delivery ZIP на тимчасовому диску втрачені й не видаються як доступні файли. Попередній c075 комплект відтворено за його receipt; фінальний виправлений комплект має новий a4c Windows receipt й окремі ідентичності.

## 9. Межі переданого профілю

Комплект приватний і непідписаний. Authenticode видавця та production authority не налаштовані. Це не приховує й не скасовує виконані перевірки встановлення, оновлення, збереження та відновлення.

Ручне NVDA/Брайль, фізичний мікрофон і відтворення, слухова оцінка, довгі постановки на вибраних нейронних голосах, реальні ASR/діаризація, локальний переклад, LLM/нейронна музика та якість усіх 135 мов мають окремі NOT_RUN/NOT_CLAIMED. Нативні назви, фокус, клавіатурні події й реальний SAPI/FFmpeg перевірені лише в описаних обсягах. DTD та EPUBCheck не замінюють повну сумісність усіх зовнішніх читачів.

Відомий XLS FAIL на зовнішньому Linux LibreOfficeDev 26.8 alpha з попереднього приймання OCR залишається у своєму записі; цей Windows-профіль не включає LibreOffice. Підготовлені локальні бібліотеки не залежать від наявності приватного корпусу Carr.

## 10. Докази й відтворення

Текстові первинні докази та перевірки передані у `Resonance-Product-Evidence-20261202.zip`. Внутрішній manifest містить кожний шлях, розмір і SHA-256. Фактичні розмір, SHA-256 архіву та кількість записів зафіксовані в окремому [receipt фінального архіву](res02-installed-product-20261202/res02-final-evidence-bundle.json); його власний hash не вбудовується назад у цей текст.

[Підсумкова кваліфікація](res02-installed-product-20261202/res02-final-qualification.json) прив'язує переданий ZIP, точний Windows wheel, поточний повний audio receipt та окремий 4b2 native continuation до фактичних ревізій. [Інтеграційний readback](res02-installed-product-20261202/res02-final-code-integration.json) підтверджує merge `da32023018261ef741fce65bbca4ad2a6b8fe393`, обидвох очікуваних батьків та повне дерево, тотожне кваліфікованому a4c. [Незалежний фінальний audio review](res02-installed-product-20261202/res02-a4c-audio-independent-review.json) окремо звірив raw artifact, всі 438 runtime SHA, повні counts, строгі вибори та 17 початкових failure IDs. [Межа щодо чотирьох warnings](res02-installed-product-20261202/res02-a4c-audio-warning-evidence.json) зберігає факт недоступності текстів, без оцінки їхньої причини чи серйозності.

Реєстр WORK_STATUS і CLOUD_HANDOFF зберігають DONE лише для фактично завершених обсягів. Первинні 36 DONE, один XLS BLOCKED, давні FAIL/NOT_RUN і початкові записи залишені; завершені результати цього запуску додані з конкретними доказами.

Первинні результати, межі й невдалі спроби збережено разом з прийнятими повторами. Моделі, особисті бібліотеки, ключі й сторонні runtime-бінарники не входять до текстових доказів. У попередньому 584 індексі з 47 записів 44 доступні байт у байт; три локальні-only записи втрачені й явно позначені unavailable. Жодного замінника історичного PASS не створено; [recovery mapping](res02-installed-product-20261202/historical-584-recovery.json) фіксує точний стан.
