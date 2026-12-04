# DONE: походження встановлених пакетів у дочірніх тестових процесах

**Історичний wheel-прогін — 191 PASS із явним попереднім імпортом installed roots лише в перевірочному середовищі.** Його джерело — `2979595cd38bca19c28275ce8990daf4bcb04048`, дерево `ea34a1766aad3cfe41640eab468269ef81c8e6da`. Цей результат доводить поведінку встановленого application payload; він не підміняє приймання виправленого штатного runner.

**Фінальне штатне виправлення — 15 PASS без environment prebinding, 59 PASS чинного runner і 3 PASS нової spawn-матриці.** Код прив'язаний до наведеного нижче SHA-256. Звичайний installed-прогін усіх 191 cases на наступному опублікованому commit тут ще **NOT_RUN**. Windows/native, новий owner ZIP і загальний продукт цими локальними результатами не приймаються.

## Виявлений збій та виправлення

Незмінений `ci_check --installed` звіряв установлені пакети в pytest-батька, після чого pytest додавав тестовий source root перед site-packages. `multiprocessing.spawn` успадковував цей порядок, але не вже імпортовані package objects. У контрольному повному модулі SQLite було **15 PASS**, проте всі дев'ять spawned children завантажили `bootstrap` і vendor hasher із робочої копії. Перевірка installed-only походження — **FAIL**, і цей результат збережено.

Проміжне переставляння installed sites перед source root виправило походження застосунку, але реальна regression-матриця дала **2 PASS / 1 FAIL**: сторонній regular пакет `tests` у залежностях закривав цільовий тест при unpickle. Проміжний варіант відхилено.

Фінальний runner після перевірки обох коренів і всього Python inventory створює приватний spawn main-файл у чинному контрольованому каталозі тесту. Перед завантаженням цільового тесту він тимчасово вибирає перевірені installed sites, імпортує лише `carr_library` та `bootstrap`, перевіряє точні `__file__` і `__path__`, а потім відновлює попередній `sys.path` у `finally`. Тестові помічники зберігають своє звичайне походження. Штатні `-c`, source mode, мережеві правила, budgets, verdict logic та owned descendant cleanup збережено. Application-код не змінено.

## Результати та межі

| Окремий склад | Фактичний результат | Квитанція |
|---|---|---|
| Початковий `2979595c`, без environment prebinding | 15 PASS; installed-origin FAIL у дев'яти дітей | [control](unmodified-origin-control.json), [повний log](unmodified-origin-control.log) |
| Свіжий wheel `2979595c`, validation-only prebinding | 191 PASS, 0 FAIL/SKIP у восьми повних модулях | [підсумок](historical-installed-191.json), [повний log](historical-installed-191.log) |
| Regression-матриця на початковому runner | 1 PASS / 2 FAIL | [повний log](original-297-three-cases.log) |
| Regression-матриця на відхиленому installed-first hook | 2 PASS / 1 FAIL | [повний log](rejected-installed-first-hook.log) |
| Фінальний spawn guard, справжній SQLite commit/death | 15 PASS; батько й дев'ять дітей використовують installed modules | [квитанція](spawn-guard-15.json), [origins](spawn-guard-origins.json), [повний log](spawn-guard-15.log) |
| Фінальний guard, чинний `test_ci_check.py` | 59 PASS + 62 успішні subtests | [повний log](runner-59.log) |
| Фінальний guard, нова повна spawn-матриця | 3 PASS, 0 FAIL/SKIP | [незалежний огляд](spawn-regression-review.json), [повний log](final-spawn-guard-three-cases.log) |
| Фінальний склад, два повні runner-модулі разом | 62 PASS; 62 успішні subtests окремо | [повний log](source-composed-62.log), [workflow/source review](composed-62-and-workflow-review.json) |

Кожен із трьох нових випадків запускає два справжні дочірні процеси: нормальне завершення і `os._exit(73)`. Перевіряються різні PID, точні package/helper origins і коди завершення. Охоплено source mode зі стороннім пакетом `tests`, installed mode без конфлікту та installed mode з таким конфліктом. Spawn і успішний результат не замінені mocks.

Фінальні байти:

- `scripts/ci_check.py`: `464946ccefa23b6ad991d7e7f8ccc585b35fdc5cf2267066317fc5ac01c99472`.
- `tests/packaging/test_ci_check_spawn_origins.py`: `6c16f9dd5082dcd583868abc05e23676f09822a399d8ed5eb388b5760954164d`.

Обидва runner-модулі додано лише до source-вибірки owner workflow: **65 → 67**. Installed-вибірка зберігає **77** входжень, зокрема ті самі вісім application-модулів / 191 case. Оригінальні selectors, native/Setup/NVDA/archive checks, budgets і permissions збережено; hashes та незалежний огляд зафіксовані в наведеній combined-квитанції. Combined62 не додаються повторно до окремих 59 і 3.

## Wheel та походження виконаного коду

Новий wheel зібрано з точного Git-архіву `2979595c`, встановлено в окреме середовище і перевірено штатним `packaging/source_wheel.py`: **475 Python-файлів / 546 payload files**, розмір **2 734 225 bytes**, SHA-256 `d237d92ce7c0fcea7a51cb444af838886418b24c367db0b9f06ceaf46f17960e`. Залежності використано без повторного завантаження. [Wheel proof](source-wheel-proof.json), [build/install log](build-install.log).

Історичні 191 cases — рівно **40 + 12 + 51 + 24 + 12 + 23 + 14 + 15**; усі distinct PASS node IDs збережено в [повному списку](historical-completed-nodes.json). Спостережено 68 унікальних production-модулів і просторів імен у восьми pytest-процесах та дев'яти SQLite-death дітях. Усі 2 499 відстежуваних входів і повний installed Python inventory незмінні до й після виконання. Точні source, test, observer та inventory hashes є в [input bindings](input-bindings.json) і [aggregate origins](historical-origins.json).

У фінальному 15-case прогоні спостерігач тільки читав origins; environment prebinding було вимкнено. Дані дітей записані під час справжнього `sqlite3.connect`, до `os._exit`. Сирий observer класифікував spawn за надто широким substring; новий коментар у батьківському коді теж містив цей substring. Підсумкова квитанція визначає ролі за точним збереженим аргументом `--multiprocessing-fork`: один батько і дев'ять дітей. Origins, bytes, outcomes та первинні квитанції не змінено. Наступний observer уже використовує точний аргумент і не має коду environment prebinding.

Незалежні огляди підтвердили код, regression assertions, source bindings, повні logs та межі приймання. Ця папка зберігає початкові FAIL і відхилений проміжний варіант поряд із прийнятим виправленням.
