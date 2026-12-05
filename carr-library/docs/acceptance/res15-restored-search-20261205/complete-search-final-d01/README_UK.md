# Окремий доказ зведеного source d01: відновлення й повний дослівний пошук

**DONE тільки для Linux source `d01f84eacbb83eee3b8f81373c1aa343b4a7e4b9`.** Один фактичний сценарій дав **1 PASS, 0 FAIL/ERROR/SKIP**: JUnit **42.038 s**, driver **42.348870658 s**. **Windows, installed і NVDA — NOT_RUN у цьому доказі.** Результат належить цій зведеній версії; наступні ревізії та поточний Windows-кандидат ним не прийняті.

Точна композиція з composition-receipt.json всередині архіву:

- Source tree: `7377aae78c09c102030d733f3b1ba893a155f160`.
- Application blob: `931b16465854df8f1444d3f968d1f01572e4b281`.
- Literal-search blob: `947bf6cd8e83e418a49aef511506a1f4d911e860`.
- **2743 input-файли незмінні** до/після виконання.

Сценарій зберіг усі перевірки 520 різних TXT/PDF/DOCX/EPUB оригіналів, 524 фактичних імпортів, повної пагінації, checked backup, фізичного видалення live-коренів, restore, byte identity, SQLite integrity/foreign keys, трьох незмінних цитат і збереженого запиту. Повний дослівний пошук перевірив перші 100 результатів у глобальному порядку та видання на позиції 520 у восьми mode/scope випадках. Backup містить **520 assets, 3632119 B**, manifest SHA-256 `2d8582534bf0e8025d58c6d61ced00923bffc391dfa3ff99ade0572e71d52cd9`.

Від уже прийнятого donor probe для `a5816c56cf012d0e4b5a6192670cfca141e52a55` змінено лише `SOURCE_SHA`: **усі 55 assertions незмінні**, inverse відтворює donor побайтно. Donor probe SHA-256: `08dd9b0349feddbd625f7d79dd73caa6d6bbebbbf1f5876bdfc96e2525e5206b`; перевірений composition probe: `b4b400510a32e4f8d51fb6da653f8a636ee9030332e1510ab44ab5dec33046f9`.

- [Незмінений оригінальний artifact.zip](artifact.zip): **25 файлів, 302230 B**, SHA-256 `24d0a731083d070be19988f651efb403c9726b8dc64e22733b1f5b016aac468f`.
- [Оригінальний result.json](result.json) з exact source, counts і NOT_RUN межами.
- [Оригінальний probe-derivation.json](probe-derivation.json) з точним походженням probe.

ZIP містить raw log, JUnit, вісім фаз, runtime/command/dependencies, інвентарі до/після, composition receipt та вихідні й похідні probe з diff. SHA-256 raw log: `6ade34a5628de4e5d68a4bdf926c703c8703c3cf69f23489c47b482492835616`. Оригінальний ZIP звірений за SHA-256 і 25 CRC без перепакування. Цей документаційний запис не запускав нових тестів і не змінював runtime, probe або workflow.

[Нативний Windows/Linux доказ `5e7` / `dff`](../README_UK.md) і [Linux donor `a581`](../complete-search-2455/README_UK.md) залишаються окремими результатами з власними джерелами, часом і підрахунками.
