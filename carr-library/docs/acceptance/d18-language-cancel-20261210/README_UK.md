# D18: скасування оновлення мовних доказів — DONE_SOURCE_TWO_OS

Після завершення worker, але перед callback інтерфейсу, Cancel раніше не зупиняв заміну попереднього переліку голосів або мовних доказів. Тепер неприйнятий результат відхиляється, попередня матриця зберігається, кнопки відновлюються, початкова помилка worker не втрачається. Повідомлення доступні українською й англійською. Загальний Desktop.run_job, каталог, raw diagnostics, engine/runtime/source/proof identity та кваліфікаційні статуси не змінені.

## Перевірений обсяг

Точний source `0b60aabed0e6b4dd4aeea0abe8618889906026b0`, tree `0ed821c3d2490f836988a4e04b508417ec5c8e77`, product tree `5fd9be1756015ea6f57829b66c1f45d3bd47efeb`. Локально перевірений `7804ccebcc37fc5d054d8e6ff22a6fd22760273e` має те саме дерево. Root незалежно прочитав повні зміни, 13 нових випадків і фактичний Desktop.run_job перед першою source-публікацією.

[Перший source run 48503851665](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48503851665) завершив обидві системи успішно: Ubuntu job `149004606249`, Windows job `149004606506`. Кожна система виконала всі чотири повні модулі: **76 PASS, 0 FAIL/ERROR/SKIP**, включно з усіма **13 унікальними новими випадками**. Результати двох систем не додаються як різні сценарії. Початковий Linux baseline — **6 FAIL / 7 PASS**; оригінальні logs/XML збережено.

Обидва первинні ZIP незалежно завантажено: size, SHA-256, CRC всіх п'яти entries, exact tested commit/product tree, повні JUnit counts та всі 13 випадків перевірені. API digests збігаються з фізичними ZIP і первинними upload logs. Тут збережено первинні ZIP, незмінені decoded job logs, baseline та local complete logs/XML; `MANIFEST.json` містить їхні SHA-256.

## Межі

Справжній canonical catalog, локальне читання JSON і звичайні callbacks; синтетичні metadata і тестовий transport wx. Це source-приймання. Actual model inference, мовна/акустична якість, фізична клавіатура, ручне NVDA, повний D18, Plan 1 і кінцевий продукт не прийняті цією перевіркою. Діагностичний workflow тимчасовий і вилучається з integration head після приймання; кваліфіковані три production/test postimages мають залишитися точними.
