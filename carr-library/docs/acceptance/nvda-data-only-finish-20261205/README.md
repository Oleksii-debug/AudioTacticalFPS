# DONE — підготовка точного portable NVDA без запуску екранного читача

Джерело: `758d21867c18e7dfd16884862187ff042feb7bd7`, tree `e03f737c62776cccd152a72b14e4039f499ba820`; локальна перевірена ревізія `08c4a206f7b2b2e8ca8bcec2e1dbceeaef7ccb1a` має те саме повне дерево.

Виправлено підготовку офіційного NVDA 2026.3.2: його NSIS archive розпаковує відомий локальний 7-Zip у власній обмеженій родині процесів. Portable layout відтворює `copyProgramFiles` і `createPortableCopy` з точного upstream `4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42`: без top-level userConfig/systemConfig/nvda.exe, із точною копією nvda_noUIAccess.exe як nvda.exe. Жодний NVDA або його launcher під час підготовки не стартує.

Попередній Windows run 47510177320 збережено повністю. Він підтвердив виправлений вибір Speakers endpoint, але завершився FAIL: launcher встановив глобальний COM proxy, чужий процес утримував IAccessible2proxy.dll після нормального завершення owned launcher. Новий шлях усуває саме цей передчасний запуск; він не вбиває чужі процеси і не ігнорує помилки очищення.

DONE у власних межах: усі 8 первинних модулів плюс новий модуль допуску — 204 PASS, 0 FAIL/ERROR/SKIP. Усі первинні 25 тестів portable setup збережено; повний модуль тепер містить 47 cases. Справжній pinned archive відтворив 1 878 файлів / 341 143 584 байти; повний SHA256 manifest збігається з незалежним читанням офіційного payload. Після freeze exact source admission та повторне читання всіх файлів пройшли без нової копії. Runtime reader повторно перевіряє весь payload перед фактичним стартом NVDA; усі первинні вимоги до підписаного драйвера, власного endpoint, run/attempt, мовлення та аудіо збережено.

Це Linux source/data qualification. Фактичне нове Windows NVDA-приймання та завершення всього продукту тут не заявлено. Первинний receipt до freeze збережено під його справжнім старим source label; окремий frozen-source receipt встановлює нове точне походження. `manifest.json` містить точні SHA256 кожного незміненого оригіналу в `raw-evidence.zip` і посилання на первинні upstream джерела. Бінарний дистрибутив NVDA не включено.
