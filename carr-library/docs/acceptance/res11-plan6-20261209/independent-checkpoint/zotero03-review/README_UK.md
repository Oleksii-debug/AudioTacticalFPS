# Незалежне фактичне приймання Zotero 03de

**Вердикт: QUALIFIED_ACTUAL_ZOTERO_RESTART_RESTORE_REEXCHANGE.** Прийнято конкретний обсяг на `03de044bc54a322474a51effc408603d089c7d8c`, runtime tree `179081fa0b488638cb772ec11991f0239526ea88`: звичайний експорт продукту → фактичний Zotero → перезапуск → зворотний імпорт, фізичне видалення й відновлення бібліотеки, потім повторний фактичний обмін у нових профілях.

Первинний [run 48310428296](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48310428296) завершився SUCCESS. Повні журнали, два успішні evidence ZIP і початковий невдалий Windows ZIP збережені. `verify_zotero03.py` незалежно прочитав артефакти, звірив GitHub SHA256, усі вхідні/вихідні файли, actual API response hashes, native процеси, DOCX manifests і сформував `zotero03-independent-review.json`.

| Первинне виконання | Windows retry | Linux original |
| --- | --- | --- |
| Job | 148334497969 | 148325810149 |
| Attempt | 2 | 1 |
| Source | 266 PASS, 0 FAIL/SKIP | 266 PASS, 0 FAIL/SKIP |
| Час source-тестів | 259.998 с | 19.800 с |
| Нові профілі / server IDs | 4 / 4 | 4 / 4 |
| Фактичні запуски процесів | 8 | 8 |
| Зворотні імпорти metadata | 3 до + 3 після restore | 3 до + 3 після restore |
| Точні source editions | 2 | 2 |

Linux job `148334502311` у latest attempt є перенесеним результатом початкового `148325810149` з тими самими часами. Він не рахується додатковим виконанням.

## Що перевірено

Усі чотири native bridge proofs кожної ОС належать реальному Zotero **10.0.10** з фіксованих офіційних пакетів. Кожний профіль спочатку порожній, без облікового запису й синхронізації. По два різні PID відкривали ту саму базу з тим самим server ID; повторного імпорту під час другого запуску не було. Кожна пара мала 24 успішні actual API requests, зокрема рівно один Connector import. Експорти RIS, CSL JSON, BibTeX, APA HTML, дані items та сформовані citation/bibliography збереглися після перезапуску.

Два початкові профілі перевіряють бібліографічні записи та source-locator notes. Після `shutil.rmtree` власної бібліотеки й authored originals продукт реально відновив backup, знову відкрив бібліотеку та повторив обмін у двох інших порожніх профілях. Вхідні RIS до й після restore збігаються байт у байт. Первинні runtime assertions підтверджують точні assets, revisions, evidence, quotations, source locators, незмінний backup, SQLite integrity та foreign keys.

DOCX manifests незалежно розібрані зі збережених файлів. Початкові дві цитати `[1, p. 1]`, `[2, p. 1]` після явного редагування й вставки стали `[1, p. 2]`, `[2]`, `[2, p. 1]`. Manifest edited/reopened/restored збігається; записи двох editions збережені. `quotation_verified` і `visible_edits_verified` залишаються false: форматування не видає вручну задані сторінки за перевірені джерельні позиції.

Синтетичний приватний текст залишився у внутрішньому evidence й відсутній у зовнішніх metadata/notes/exports. Zotero source notes містять лише `Source locator: Segment 1 (unpaginated)`; точні quotation markers не передані як metadata. Імпорт зовнішніх бібліографічних записів не створює в продукті вигаданих source editions.

## Збережений FAIL і межі

Початковий Windows job `148325811015`, attempt 1, **FAIL**: source gate перерваний незмінним лімітом п'ять хвилин. У журналі 246 PASS із 266 потрібних; частковий JUnit містить 246 іменованих cases та один порожній вузол перерваного case. Фактичний Zotero-обмін тоді **NOT_RUN**. Artifact `16291226445`, SHA256 `6cbdc88cfd7ef800bbf1dbdfac05ea5a42098de3755cf59900217a98ed3839e2` збережений разом із первинним журналом.

У Windows усі вісім власних процесів потребували forceful stop, після чого відновлення й точні дані підтверджені; graceful exit не заявляється. Linux завершував власні процеси через SIGTERM. Усі власні сервери зупинені.

RIS зберігає book page extents. Фактичний Zotero CSL JSON подає їх як `number-of-pages`, BibTeX BOOK їх пропускає. Продукт явно попереджає про перетворення й не вигадує відсутній діапазон.

Цей receipt належить лише runtime **03de**. Подальший CSL renderer у stack #3645/#3664 потребує власного source/render доказу; попередній runtime receipt не підміняє його. Microsoft Word не запускався; прийнятий альтернативний external application — Zotero. Немає заяв про ручний GUI, збірку/встановлення застосунку, фізичне вимкнення живлення чи весь Plan 6 DONE.
