# Фактичне складання wheel і Windows launcher — DONE у визначеному обсязі

3 грудня 2026 року GitHub Actions успішно виконав виправлений first-party build для незмінного джерела `b81c6650763e5ed874e2201698c1acc3f22e32f0`, tree `729c8e101bbb9298140a2984b458275017e13d6e`.

- [Run 47048850587](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47048850587), job `144055331841`: **SUCCESS**.
- Фактичний час job: 08:49:49–08:50:56 UTC.
- Створений wheel: 2 652 295 байтів, SHA-256 `4623ca3ca58d2ad95fa8be2674bf6b23e969a1c841ea944413dd150bf829bebe`.
- Перевірка wheel звітує 535 файлів payload і 464 обов’язкові runtime-файли, прив’язані до цього commit/tree.
- Створений Windows x86_64 GUI launcher: 14 336 байтів, SHA-256 `adeb3c5a2ab42f997da1c6e4285ce4e0104f9339eca6eae5b52842d32c06c950`.
- Launcher побудовано у Linux через зафіксований Zig 0.14.1; джерела launcher і байти toolchain звірено. Процеси builder/compiler були обмежені наявним власником процесів.

## Першоджерела

`original-job.log` містить повний декодований текст фактичного job, отриманий через GitHub API. SHA-256 збереженого UTF-8 тексту: `cfc374146c068d2f7d8ccf1c2721e4b7781be5a6432e1cdc3e0c7d91beb0f96d`; розмір 53825 байтів.

`logged-source-identity.json` і `logged-build-receipt.json` — розібрані JSON-об’єкти з одиничних фактичних записів `FIRST_PARTY_SOURCE` і `FIRST_PARTY_BUILD` цього журналу. Форматування JSON відновлено для читання; байтова тотожність окремим JSON-файлам усередині ZIP тут не стверджується.

`actual-build-review.json` фіксує зіставлення source commit/tree, успішного результату, повідомлень upload та метаданих обох Actions-артефактів:

| Артефакт | Байти | SHA-256 ZIP |
|---|---:|---|
| [First-party outputs 15701079450](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47048850587/artifacts/15701079450) | 2 611 431 | `8cf03540e8813d09d5b997fad6a5d8bba165235291a583229a4f65b9b9202fbb` |
| [Build logs 15701117874](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47048850587/artifacts/15701117874) | 4 180 | `0812f4a35cb104498f661c713c4d0b67f4d9e8b30e930956f1883df25309bdd5` |

## Межі результату

DONE стосується фактичного first-party складання та перевірки зв’язку результатів із точним b81 source. Початкові workflow-validation FAIL у runs `47045560927` і `47045559407` збережені як історичні результати; цей успішний запуск підтверджує виправлення.

Завантаження й незалежне перечитування байтів цих двох ZIP після job тут **NOT_RUN**. Native Windows execution, installed acceptance і NVDA acceptance цим Linux build **NOT_RUN**. Launcher залишається unsigned. Перевірка не стосується новішого canonical wheel, зовнішніх runtime/model/owner пакетів чи нових прав на розповсюдження. Frozen b0 delivery-архіви цією документацією не змінюються.
