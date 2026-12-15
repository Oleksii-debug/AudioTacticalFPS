# Точний 43d63: source, Windows reader, SAPI та встановлений wheel

[Запуск 48429212387](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429212387),
attempt 1, завершився **SUCCESS** 2026-12-09 о 23:23:09 UTC.
Джерело: `43d63a9a55488bc33fcc0baf5f3c3cf696bb3785`;
дерево: `3299f226b2a4807c7b7f3678efc5a34fb8686ce2`.
Воно точно дорівнює перевіреному локальному дереву `a9f690eae5cdb3da180772a0728cfa937583d415`.

[Квитанція приймання](gate-receipt.json) містить exact job/artifact IDs,
усі результати, часові межі, SHA256 і розміри збережених первинних файлів.
Попередній результат 646 тестів належить `86dd75` і залишається окремим доказом.

## Фактично виконано

| Перевірка | Результат | Первинний доказ |
| --- | --- | --- |
| Linux source, job 148750953131 | 19 повних модулів, **676 PASS, 0 FAIL/SKIP** | [Source log](linux-source-tests.txt.gz) |
| Windows source, job 148750952948 | Ті самі 19 модулів, **676 PASS, 0 FAIL/SKIP** | [Source log](windows-source-tests.txt.gz) |
| Windows installed application wheel | Ті самі 19 модулів, **676 PASS, 0 FAIL/SKIP** | [Installed log](windows-installed-tests.txt.gz) |
| Native Read aloud, EN / UK | **36/36 PASS у кожній локалі**, початковий ліміт 30 секунд | [EN](native-en.json), [UK](native-uk.json) |
| Native SAPI із джерела | **1 тест PASS**, два сценарії з реальними голосами | [Result](sapi-native-source.json), [log](sapi-native-source.txt) |
| Native SAPI з установленого пакета | **1 тест PASS**, ті самі два сценарії | [Result](sapi-native-installed.json), [log](sapi-native-installed.txt) |

676 — той самий вибраний набір контрактів у трьох умовах виконання, а не
2028 різних тестів. Окремий SAPI module має один pytest case на кожну Windows
фазу; його два внутрішні сценарії не зараховуються як два додаткові тести.
У source cohort входять усі 14 випадків нового обмеження часу SAPI inventory.

Actual Windows source cohort тривав 82 секунди, installed — 83 секунди
за первинними timestamps Actions steps. Native SAPI steps тривали відповідно
7 та 1 секунду. Початкові окремі ліміти збережені: 3 хвилини для кожного SAPI
step, 5 хвилин для installed cohort і 20 хвилин для job.

Кожен із 19 installed модулів та окремий installed SAPI module перевірили
походження і точні байти всіх **524 Python-файлів**. Installed interpreter:
`D:\a\_temp\resfinish-usability-python-48429212387-1\Scripts\python.exe`,
Python 3.11.9, wxPython 4.2.4 msw / wxWidgets 3.2.8. Обидва Windows `pip check`
пройшли; Linux `pip check` також пройшов.

## Реальні голоси SAPI та керований збій основного транспорту

Звичайний SAPI5 engine повернув два реальні canonical voice IDs за **5,469 с**
із джерела і **0,406 с** з установленого пакета. В обох випадках працював
звичайний основний транспорт (`uses_native_worker=false`).

Другий сценарій підміняє тільки основний виклик так, щоб він видав
`TimeoutError`. Реальний ізольований COM worker повернув ті самі два IDs
із revision `native-comtypes/1`: **0,250 с** із джерела та **0,235 с** з
установленого пакета. Каталог голосів і відповідь native worker не підмінені.
Це доказ переходу на реальний fallback після керованого timeout; реальне
зависання PowerShell і очікування десяти секунд у цьому сценарії не заявляються.

Обидва engine мають inventory timeout **10 с** і незмінений synthesis timeout
**300 с**. Exact engine SHA256 в source та installed results:
`cbd20f8314aab8ab87a6ca207675dc904094878e98e67f7d90a1e6562ae96a55`.
Installed result вказує саме на engine у перевіреному `site-packages`.
Синтез звуку, NVDA та прослуховування цим inventory-тестом не виконувалися.

## Native reader і цілісність джерела

EN/UK probe використовує справжні wx.TextCtrl і native button event.
Незмінений оригінал із CRLF/emoji та явно відредагована копія пройшли окремо;
передані текст, source location, виділення та курсор звірені з очікуваними.
Читання не зберігає копію, власних вікон після cleanup немає.

Перед запуском перевірено 57 source module records (48 Python-файлів і
9 namespace packages), після — 113 (104 Python-файли й ті самі 9 namespaces).
В обох фазах перевірено 4 bootstrap Python-файли. Оглядач окремо звірив
усі наведені source SHA256/Git blobs із exact Git-bound wheel bytes.

Source inventory містить 3060 файлів: карти до/після збігаються на кожній ОС
і між Linux/Windows. JSON-квитанції можуть відрізнятися переносами рядків і
метаданими до/після; рівність стосується карти файлів.

Обидва reader probe виконані **до встановлення застосунку**, перехоплена лише
межа відкриття live reader. Вони не є installed UI, TTS або NVDA прийманням.

## Прийнятий application wheel

[Артефакт 16347227386](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429212387/artifacts/16347227386)
містить тільки wheel та дві квитанції. ZIP: **3 122 596 байтів**,
SHA256 `200c1126145eca339529780cadfe2da866039165f981349ecdac02903898e559`.

`universal_research_library-0.2.0.dev3-py3-none-any.whl`: **3 176 205 байтів**,
SHA256 `07a5b125cad0e6d6f2fbbc6826526679d6967ca8f958e822af8c8d1a269addfa`.
[Незалежний read-only огляд](independent-wheel-review.json) прийняв усі
613 RECORD entries, 596 source payload files та 524 Python-файли.
Метадані, залежності/extras і entry points відповідають exact `pyproject.toml`;
незмінний Git verifier відтворив [source proof](wheel-source-proof.json).
Обидві proof JSON побайтно збігаються у wheel artifact і Windows diagnostic
artifact. [Докладний результат огляду](independent-wheel-validation.json.gz)
збережений окремо від CI виконання.

Wheel зібрано й установлено без мережі, dependency build або dependency install
на цих етапах. Артефакт віддано лише після кінцевого admission. Додаткові
dependency wheels, native runtimes і моделі всередині відсутні; наявний
vendored source та його ліцензії збережені. Для запуску цього application wheel
потрібні окремо встановлені сумісні залежності. Повний автономний Windows setup
у цьому workflow **не зібраний**.

Installed native scope тепер включає лише **SAPI5 inventory і real native
fallback**. Installed native UI, speech synthesis, NVDA, фізична клавіатура,
прослуховування та model inference — **NOT_RUN у цьому workflow**. Він не
підміняє окреме director/NVDA приймання і не змінює попередні FAIL receipts.
Повна поставка й весь продукт залишаються **IN_PROGRESS**; повний початковий
план цим записом не закрито.

## Первинні файли

Windows diagnostic artifact:
[16345898294](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429212387/artifacts/16345898294),
376 786 байтів, SHA256
`aab6af4dade8d4870287f72121c63b7a2a966cf8b5b4158e0168a97a7a975327`.
Linux artifact:
[16344443740](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48429212387/artifacts/16344443740),
308 336 байтів, SHA256
`b7dcfe5686f282a62ba49b6b394ac6ddf7929b59978a9569a22f3695ee29ab6b`.

Первинні job logs збережені повністю: [Windows](windows-job.log.gz),
[Linux](linux-job.log.gz). Gzip-файли розпаковуються в точні початкові байти;
квитанція містить SHA256 та розміри обох представлень. Тести, збірку,
встановлення та native запуски під час read-only огляду не повторювали.
