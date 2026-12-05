# Окремий Linux source-доказ: повний дослівний пошук після restore

**DONE тільки для source `a5816c56cf012d0e4b5a6192670cfca141e52a55` з [PR №2455](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2455).** Один сценарій на CPython 3.12.16 / pytest 9.0.2 дав **1 PASS, 0 FAIL/ERROR/SKIP**, process duration **41.857820113 s**. Root tree: `27f938429abc4524c2b607714d0c4de08aa1f258`. Windows, встановлений застосунок, NVDA та current-final — **NOT_RUN у цьому доказі**.

Початковий маршрут збережений: 520 різних TXT/PDF/DOCX/EPUB оригіналів, 524 фактичні імпорти, повна пагінація, checked backup, фізичне видалення live-коренів, restore, byte identity, SQLite integrity/foreign keys, три незмінні evidence records і saved query. Додано перші 100 повних дослівних результатів у глобальному порядку та видання на позиції 520 у phrase/word/terms/advanced для колекції й усієї бібліотеки — вісім точних перевірок. Розділення scope та thematic/semantic admission guard збережені; 2626 input-файлів незмінні.

- [Незмінений оригінальний ZIP, 24 файли](artifact.zip): **290456 B**, SHA-256 `cd83d2f48d8a9ae42c158745cf66af295a12b94956b1277f899ea3487082c041`.
- [Оригінальний result.json](result.json) містить exact source, counts і NOT_RUN межі.
- [Оригінальний probe-derivation.json](probe-derivation.json) підтверджує збереження початкових assertions та побайтне відновлення baseline через inverse substitutions.

ZIP зберігає raw log, JUnit, вісім фаз, runtime/command/dependencies, обидва інвентарі хешів, обидва probe, derivation script/diff та первинний README. SHA-256 raw log: `cd526aa9401ce74fa45e8a8c76562ed8b7691720936af68f1cf3b8e4e5305177`. Baseline probe: `f1634af9c1265994b710602942e090c093a284218046986aa61a08a67da3b000`; derivative: `08dd9b0349feddbd625f7d79dd73caa6d6bbebbbf1f5876bdfc96e2525e5206b`. Архів звірений за SHA-256 і 24 CRC, без перепакування; raw files не дублюються.

Це окремий Linux source-результат нової семантики literal search. Його source, час і підрахунки не об’єднуються з [нативним Windows/Linux доказом `5e7d571` / `dffcc842`](../README_UK.md). Жодних runtime, probe чи workflow змін цей документаційний PR не додає.
