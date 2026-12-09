# RES-12: перенесення відновлення імпорту в канонічний продукт

**DONE — вузький перенос, source-приймання та фактичне ізольоване встановлення на Linux.**

База — `6d28b76d6dd4f7080465d3335b87e2862bb4a8fb`, дочірня ревізія канонічної `01691ea24ea919b76aff8083a7fa489ac06ec506` зі збереженим виправленням native modal owner. Донор — `d78a1d43ef253d766b1cc9230f8894ff92bf9568`; дерево коду цього окремого кандидата до додавання доказів — `1d6f28e6446e1871b6ae10af8d918bd60da79da9`.

## Що перенесено

Три модулі імпорту та SaveAll побайтово відповідають перевіреному донору. Зі Storage перенесено лише конструктор, власника зовнішньої транзакції та `stage_revision`; з `audio.jobs` — лише сумісне розширення `_close_stage_resource` з явним `close_errors`. Звичайний виклик далі перехоплює лише `OSError`. Інші зміни backup, migration, audio publication і canonical-specific модулів не копіювалися.

Збережено всі 23 вже наявні модулі зі списку 35 та канонічний `ci_check.py`, включно з його function selectors, loopback allowlist і Windows watchdog customization. Додано 12 відсутніх модулів і native SaveAll probe. У двох нових тестах після фактичної помилки installed collection уточнено тільки шлях імпорту helper; усі assertions, fault injections і параметри збережені. Один зайвий порожній рядок наприкінці нового 45-case модуля прибрано без зміни AST.

## Фактично виконано

| Перевірка | Результат |
|---|---|
| База до production-змін: 42 import + 10 SaveAll cases | 32 FAIL, 20 PASS, 0 ERROR/SKIP; exit 1 |
| Ті самі 52 cases після перенесення | 52 PASS, 0 FAIL/ERROR/SKIP |
| Повні 35 source-модулів, канонічний строгий controller | 785 PASS, 0 FAIL/SKIP; exit 0 |
| Source-повтор двох модулів після виправлення helper imports | 83 PASS, 0 FAIL/SKIP |
| Повні 35 модулів із фактично встановленого wheel, Python `-I` | 785 PASS, 0 FAIL/SKIP; exit 0 |
| Додаткова незалежна перевірка звичайного cleanup helper | 30 PASS, 0 FAIL/ERROR/SKIP |

52 і 83 повторюють частину тих самих 785 cases та не додаються до їхньої кількості. Source і installed — два середовища виконання тих самих 35 модулів. Перед кожним installed-модулем controller звірив усі 474 задекларовані Python-файли обох пакетів із цим вихідним кодом. Середовище нове; `carr_library` і `bootstrap` імпортуються з його `site-packages`, не з checkout. Wheel, версії залежностей, первинні журнали та SHA256 наведені в [acceptance.json](acceptance.json).

Початкові 32 відмови, обидві помилки installed collection і невдала спроба встановлення тільки з порожнього локального cache збережені. Їх не замінено успішними журналами.

Пробіли у первинних pytest traceback рядках `baseline.log` і `baseline.xml` збережені побайтово разом із SHA256. Перевірка whitespace для production, tests і workflow проходить; повний `git diff --check` додатково показує саме ці успадковані пробіли сирого доказу.

## Відкриті межі

**IN_PROGRESS — загальний контракт редагувань під час SaveAll.** Незалежна перевірка відтворила окремий випадок: останній callback зворотного проходу змінює вже перевірений інший документ, але deferred close проходить. Це ширша межа успадкованого обмеженого проходу, а не нова помилка перенесення. Executable proof та його результат збережені як `independent-late-reverse-edit.py` і `.json`; нульовий exit цього proof означає відтворення небажаного закриття. Окреме виправлення через observable edit generation не входить до зафіксованих тут шести production-файлів.

Native Windows, фактичні NVDA/фізична клавіатура та кінцеве приймання всього продукту цими Linux-прогонами не підтверджені. Новий workflow прив'язаний до точного head і залишає native EN/UK окремою виконуваною умовою.
