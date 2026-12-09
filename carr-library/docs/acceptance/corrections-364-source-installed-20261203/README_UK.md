# Виконані регресії 364: source і встановлене колесо

Exact source: `364d3ae9d9afa644c8fccd6a869a68da3f4d8aec`; tree: `0913cae66e58598243faf4e63c8d9097315a3150`.
[Первинний запуск](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47070819317).

Windows Server 2022 / CPython 3.11.9 та Ubuntu 24.04 / CPython 3.11.18 завершили по 11 повних модулів: **411 PASS з source та 411 PASS після окремого встановлення**, нуль FAIL/SKIP. Це повторення тих самих випадків, а не чотири незалежні набори функцій. Для кожного installed-модуля strict runner перевірив origin та точну відповідність усіх 464 Python-файлів джерела. Windows використовував справжній pinned FFmpeg 9.1; Linux — встановлений системний FFmpeg.

Прийнятий обсяг: provenance та відновлення audio receipts, конфлікт завершеного результату без повторного рендеру, зупинка, історичні playlist/publication/schema fixtures, справжня Windows аварійна зупинка SQLite, terminal diagnostics та UTF-8 supplied-worker child. Точні назви й кількості модулів наведені в acceptance.json. 68 NVDA-контрактів тут не є запуском NVDA.

Повні незмінені декодовані журнали збережено поруч. Їхній SHA-256 обчислений незалежно після повторного отримання первинних job logs. GitHub artifact digests наведені як metadata/uploader evidence; ZIP не був незалежно декодований цим оглядом. Цей результат належить exact364 і не переноситься автоматично на новий спільний source або остаточний комплект.
