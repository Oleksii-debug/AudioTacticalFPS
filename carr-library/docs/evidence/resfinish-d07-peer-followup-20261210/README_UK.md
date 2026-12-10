# D07 — прийнятий експорт і сумісність реальних lock-fixtures

**Локально й у фактичному Linux CI: 226 PASS / 6 повних source-модулів. Windows-приймання очікується.** База — receiver `c21f5a144cf78ee9db4777fb8c4243b98d89a775`. Production-код цим доповненням не змінено; нових повних планів або CEU DONE: **0**.

## Послідовне завершення джерельного scope

1. **Прийнято готове виправлення іншого worker.** `ec498f72bde925f4df69c04c8c6523b92abd9312`, внесений через `c21f5a14`, закрив звичайний експорт застарілого транскрипту після native вибору. Його runtime blob `9e83c9161d802129448ffc5e85ba59cf4d7d7a27` залишений побайтово незмінним. Раніше підготовлений паралельний `c3852343` не внесено. [Первинні два FAIL нашого незалежного відтворення](original-export-failures.txt) збережені; обидва випадки проходять на прийнятому peer-коді. [Peer-приймання](../../acceptance/transcription-export-authority-20261210/receipt.json) містить 128 Linux source PASS; Windows/native там явно NOT_RUN.
2. **Виправлено реальний залишок сумісності тестів.** Старий reading-copy fixture не мав `_job/root` після раніше прийнятих generation locks. На незміненому `59d92dd7`: [12 FAIL / 1 PASS](original-reading-fixture-failures.txt), [первинний JUnit](original-reading-fixture-failures.xml). Тепер використовується справжня `TranscriptionService`, коректний job ID та реальні namespace/job/worker lock-папки. Усі **8 первинних assert AST** збережені, module — **13/13 PASS**. Service-код не змінено.
3. **Додано дев'ять суміжних випадків, яких не було в peer-наборі.** Вони повторно використовують уже прийнятий retained-file fixture й перевіряють скасування після зміни перегляду під час copy checkpoint, поточну/застарілу помилку папки, відкладене попередження directory sync, повторну явну спробу та Stop після справжньої публікації. Реальний export і receipt збережені; протокольний child синтетичний, без ASR inference.

Усі шість повних модулів перевірив незмінений strict `scripts/ci_check.py`: **226 PASS, 0 FAIL, 0 SKIP, 6/6 completed**. Це 86 + 25 + 76 + 17 + 13 + 9 різних випадків на Linux / Python 3.12.16 / pytest 9.0.2. [Повний первинний журнал](local-strict-six-modules.txt), [точні хеші, команда, модулі й межі](qualification.json).

## Збережений development probe

[Окремий початковий probe з 49 випадків](development-peer-probe.py.txt) на peer-коді дав **46 PASS / 3 FAIL**, а не 49 PASS. [Первинний результат](development-peer-probe.xml) збережений. Три додаткові припущення не відтворюють чинні продуктові шляхи: штучний callback у заміненому конструкторі `NativeDialogs` (реальний клас конструктора не має) та дві прямі мутації `service.library_root` (production задає його тільки при створенні служби). Це не frozen acceptance gate. Заради цих припущень прийнятий runtime не переписувався. Чинна заміна служби, бібліотеки, session і перегляду залишається перевіреною. Остаточні дев'ять доповнень мають окремий явний scope; 49-case результат не перейменований на PASS.

## Наступне приймання

**Ubuntu 24.04 / Python 3.11.18 — фактичний SUCCESS:** [run 48502119850, job 148998718986](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48502119850/job/148998718986) на точному `3ced2eea22e46d30c2b09bbfb257c69080057e8a` виконав ті самі шість повних модулів: 226 PASS, 0 FAIL/SKIP. Прочитано повний первинний журнал; source-before/after та strict checker завершилися успішно. Artifact `16383445467` містить дев'ять файлів доказу. Його заявлений сервером SHA збережений у квитанції; незалежне завантаження ZIP у цьому записі не заявляється.

**Windows попереднього запуску — FAIL до тестів, тести NOT_RUN.** [Job 148998719456](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48502119850/job/148998719456) не знайшов CPython 3.11.18 x64 для Windows Server 2022. Це фактична помилка setup-python, а не невдача продуктового тесту. [Повний первинний журнал](windows-setup-failure-48502119850.log) і [точна квитанція](windows-setup-failure-48502119850.json) збережені без переписування цього FAIL.

Наступна вузька workflow виконує **лише Windows Server 2022 / Python 3.11.9 x64**. Обидві потрібні версії підтверджені [офіційними records actions/python-versions](exact-runtime-availability.json). Успішний Linux scope повторно не запускається. [Квитанція продовження](ci-continuation.json) фіксує побайтову Git-ідентичність усіх `src`, `tests`, `scripts`, `bootstrap`, `pyproject.toml` та обох dependency locks між прийнятим Linux source і Windows successor. Python patch-версії різні й будуть явно записані у runtime artifacts; source, тести та dependency pins однакові.

Windows gate використовує ті самі шість повних модулів і чинний strict checker, бере pytest/filelock з наявних hash-pinned locks та порівнює tracked source/test/script bytes до/після. Це необхідна перевірка нових реальних lock-fixtures на Windows; peer-квитанція її не містить. Застосунок, модель, native UI й фінальний пакет не встановлюються. Windows successor підготовлений, але його успішне виконання ще не заявляється.

Якісні FAIL D07-B, приватне/фізичне приймання D07-C та відкриті якісні вимоги D09/D10/D12 збережені. Стани D08–D12 і початкових планів цим доповненням не змінені.
