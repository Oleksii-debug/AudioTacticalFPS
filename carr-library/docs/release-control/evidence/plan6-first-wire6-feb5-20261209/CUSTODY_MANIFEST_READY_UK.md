# Frozen manifest для початкового wire6 run

Цей додаток завершує metadata-підготовку transport donor
9cdaf25d832f709708e7211f08ecd79dc1691cc2. Початкові preparation receipts
залишено незмінними; їхній MANIFEST_PENDING описує стан до цього додатка.

Manifest прив'язаний до run 48440216215, attempt 1, source
feb5e6c937f8f46bda96fa20cba3630a329f49ed. Зафіксовано всі десять початкових
ZIP: source, native, сім exposed cohort і aggregate.

Підготовка manifest читала лише metadata run/jobs/artifacts. Вона не читала
cohort logs, model responses або ZIP contents. Розміри та SHA-256 узяті з
незмінних GitHub artifact records, а не обчислені з нових відповідей. Фактичне
завантаження ZIP, CRC усіх членів і native self-tests transport reader
відбудуться лише у dedicated custody CI після review/publishing головним агентом.

| Роль | Artifact ID | Байти | Job conclusion |
|---|---:|---:|---|
| source | 16350683556 | 219325 | success |
| native | 16350822623 | 24317 | success |
| regression-v1 | 16352384216 | 348172 | failure |
| regression-v2 | 16352666827 | 348463 | success |
| regression-v3 | 16351408287 | 353390 | failure |
| regression-v4 | 16352897664 | 340362 | success |
| regression-v5 | 16351562781 | 349114 | failure |
| regression-v6 | 16354425134 | 455439 | failure |
| regression-v7 | 16354075660 | 403007 | failure |
| aggregate | 16352624684 | 19017 | failure |

**Manifest SHA-256:** 29a667c7df0133520cdd5926ab250692789a9097f1cf2a9fc0ba44c80979ced5

**Сумарний розмір десяти оригінальних ZIP:** 2860606 байтів.

Усі отримані раніше pins перевірені на незмінність. Збережено повні API metadata
responses як текст, отриманий GitHub connector; їхні values незалежно перевірені
pure JS reader. Не стверджується, що форматування connector response є байтами
початкового HTTP wire response.

Оригінальний run conclusion: **failure**. Його jobs мають буквальні
початкові conclusions у manifest та raw metadata. Вони не перезаписуються
результатом успішного перевезення артефактів. Цей додаток не визначає семантичну
якість відповідей і не змінює жодного product gate.

Збережений API job inventory містить усі первинні step outcomes, включно зі
статусами execution, model-integrity, cleanup та незалежних checks. Жоден
невдалий quality/process результат не замінюється новим запуском.

Transport result, коли його отримано, має окрему семантику: перевірено збереження
оригінальних bytes. **Actual artifact intake ще NOT_RUN; quality NOT_ASSESSED;
Plan6 acceptance NOT_DECIDED.** Published branch/workflow не створювалися цим
додатком.
