# DONE: точна Windows-сумісність очікування argv

Фактичний D2 `7d576b2c0619b6e913636f6b12659611f4dcceb7`, run `47519092372`,
job `145671175373` зібрав усі 283 source cases: **282 PASS, 1 FAIL**, без ERROR
або SKIP. Єдина відмова — POSIX-літерал argv у новому тесті панелі VB-CABLE;
справжній `str(Path(...))` на Windows закономірно використовує backslash.
Сім product reader/search модулів дали 356 PASS. Подальші native prerequisites,
NVDA і PCM stages правильно залишилися SKIPPED: цього запуску не можна
використовувати як виконане native приймання.

Оригінальний artifact `15932681286` збережено без зміни: 17 733 bytes, SHA256
`1af2e7421696f3abf93c86c9cf8b5341943e9acac98462819023acae949d841c`.

**DONE у межах test portability.** Донор `193c3310ca696319c63ec517aaae5374a89a3fd9`
змінює тільки написання очікуваного шляху через `str(Path(той самий шлях))`.
Точний executable, argv, ownership assertions і всі observer/runtime bytes
залишилися незмінними. Повторні 13 повних source-модулів дали **283 PASS**,
без FAIL/ERROR/SKIP, з declared dependencies та без встановленого застосунку.
Новий Windows native результат для цього виправлення ще **NOT_RUN**.
