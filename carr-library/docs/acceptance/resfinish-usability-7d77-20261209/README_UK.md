# Три виправлення: фактична кваліфікація 86dd75

Точне джерело: `86dd75ccb737ea3c41a58180de31f1f963db47a9`.
Scope [PR #3769](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3769):
збереження оригіналу й позицій під час Read aloud, доступне редагування та
збереження сценарію під час поточного пошуку голосів, точна причина тайм-ауту
ресурсів. Ці три виправлення — **DONE у наведених межах**. Повні початкові
плани залишаються **1/8 DONE**; цей scope додає 0 повних планів.

## Виконані перевірки

[Run 48424207009, attempt 1](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48424207009)
завершив обидва jobs SUCCESS. [Збережена квитанція](run-48424207009/gate-receipt.json)
містить точні job/artifact IDs, хеші й межі приймання. Її SHA256:
`673de12af191d0afb44760cc0defbf9d7d53bab06ba0a0b0e03ec2f1717663bd`.

| Умова виконання | Фактичний результат | Первинний доказ |
| --- | --- | --- |
| Linux source, job 148733309556 | 18 повних модулів, 646 PASS, 0 FAIL/SKIP | [Квитанція](run-48424207009/gate-receipt.json), [артефакт 16344885229](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48424207009/artifacts/16344885229) |
| Windows source, job 148733310248 | Ті самі 18 модулів, 646 PASS, 0 FAIL/SKIP | [Повний source журнал](run-48424207009/windows-source-tests.txt) |
| Windows native reader EN | 36 унікальних умов PASS, 30 секунд | [Оригінальний EN result](run-48424207009/native-en.json) |
| Windows native reader UK | 36 унікальних умов PASS, 30 секунд | [Оригінальний UK result](run-48424207009/native-uk.json) |
| Windows installed application wheel | Ті самі 18 модулів, 646 PASS, 0 FAIL/SKIP | [Повний installed журнал](run-48424207009/windows-installed-tests.txt) |

646 — число вибраних контрактів, повторених у трьох умовах виконання; це не
1938 різних тестів. Source contracts і обидві native локалі виконані перед
встановленням застосунку. Native probe використовує справжні wx.TextCtrl,
нативну активацію кнопки й callback Read aloud; перехоплена лише межа відкриття
live reader. Незмінений оригінал з CRLF/emoji та явно відредагована копія
перевірені окремо, з точним source location, виділенням, курсором і відсутністю
збереження. Перед і після перевірені джерельні модулі та bootstrap, власних
вікон після cleanup немає.

Windows interpreter: ізольований Python 3.11.9; wxPython 4.2.4 msw,
wxWidgets 3.2.8. Installed перевірки попередньо імпортують установлені пакети
й у кожному з 18 модулів звіряють усі 523 оголошені Python-файли з exact Git.
Обидва `pip check` пройшли. Карта 3052 source-файлів до/після збігається.
JSON-квитанції inventory мають різні байти метаданих (`source_tree` до запуску
й `unchanged=true` після); рівність стосується карти файлів, не всього JSON.

## Доступний wheel і незалежний огляд

[Артефакт 16343922687](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48424207009/artifacts/16343922687)
містить application wheel і дві квитанції. ZIP: 3 116 767 байтів,
SHA256 `ddc7757e3d231baeda76af3b0b15b109532a08e0643468c5fec01ca3d002c0b3`.

`universal_research_library-0.2.0.dev3-py3-none-any.whl`: 3 170 300 байтів,
SHA256 `e38cf2c555b1a3c9ceb102bd47fe39e717077e25db2050634ba2c631af1b1fe1`.
Фактичне складання та встановлення виконані без мережі й без складання або
встановлення залежностей на цих етапах. Артефакт опубліковано лише після
успіху кінцевої перевірки wheel, installed файлів і незмінності source inventory.

[Незалежний огляд](run-48424207009/independent-wheel-review.json)
має статус `ACCEPT_SCOPED_FOR_FIRST_PARTY_WHEEL`. Оригінальні байти огляду
збережені без переписування; SHA256
`60f1c77b75caad0d692fa5cdd86c6aa15f905c135e59910d468a14ffbd749265`.
Оглядач окремо завантажив саме wheel ZIP, звірив метадані й CRC, усі 612 RECORD
entries, 595 source payload files, 523 Python-файли та Git-прив'язку обох
квитанцій. Він не повторював тести, встановлення або native запуск.
Його `local_evidence` фіксує файли первинного огляду; цей каталог зберігає
сам огляд, а не дублює весь його тимчасовий workspace.

Wheel потребує сумісних залежностей. Додаткові dependency wheels, compiled
native runtimes і моделі до нього не включені; наявний vendored source та його
ліцензії збережені. Повний автономний Windows-інсталятор цим запуском не створено.
Installed native UI, NVDA, фізична клавіатура, прослуховування, синтез і model
inference у цьому workflow — **NOT_RUN**. Ці межі не змінюються через успіх
installed контрактів.

## Поточний director: UK FAIL збережений

Окремий [run 48424213607](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48424213607)
на тому самому `86dd75` має EN job 148733334970 **PASS, 288 перевірок** та
UK job 148733334499 **FAIL після 59 виконаних перевірок**. Остання пройдена
UK умова — `actual editable detached script`; наступне очікування
`Studio voice discovery settled` завершилося TimeoutError після 30 секунд.

[Квитанція збереження](native-director-run-48424213607/evidence-receipt.json)
прив'язує UK [артефакт 16342299024](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48424213607/artifacts/16342299024),
його metadata, [первинний result](native-director-run-48424213607/result-uk.json.gz),
[повний первинний job log](native-director-run-48424213607/job-uk.log.gz) та
[похідний read-only огляд](native-director-run-48424213607/failure-review.json).
Стиснення gzip без втрати байтів перевірене зворотним розпакуванням;
result точно збігається з відповідним членом оригінального ZIP.

Snapshot показує worker у SAPI discovery, який очікує завершення власного
дочірнього процесу; GUI ще зміг записати діагностику. Внутрішніх даних дитини
немає, тому точна причина її очікування не встановлена. Наступна окрема дія —
обмежити час опитування списку голосів із перевіреним cleanup і fallback,
зберегти allowance синтезу й native 30 секунд та кваліфікувати змінене джерело.
Поточний UK FAIL не виправлено цими документами.

Попередній director EN/UK PASS `48419514396` належить точному `313c411`.
Його [окремі первинні квитанції](../resfinish-usability-20261209/native-director-313/)
не підміняють поточний результат. Дві початкові невдачі reader probe також
збережені: [bootstrap import](source-native-run-48419438340.json) і
[native insertion endpoint](source-native-run-48421958554.json). Обидва
виправлення probe зберегли всі 36 умов і вихідний 30-секундний дедлайн.

## Реєстр і межі інтеграції

За [зафіксованим control e05a93e](../resfinish-usability-20261209/control-snapshot-e05a.json)
повністю завершений тільки початковий план 7: **1/8 DONE**. Три прийняті
виправлення і wheel не закривають новий повний план. Повна поставка та весь
продукт — **IN_PROGRESS**; жодний release-control статус не змінено.

[Read-only observation правил merge](merge-policy-observation.json) фіксує
root AGENTS і прочитані 2026-12-09 23:09 UTC дані GitHub: target branch
`protected=false`, required status enforcement `off`, порожні contexts/checks
і rulesets; raw PR має `mergeable=true`, `mergeable_state=unstable`.
Назви workflow самі не визначають required status. Це спостереження не є
скасуванням UK FAIL, дозволом обійти захист або прийманням усього продукту.
Рішення про scoped інтеграцію має зберегти цей FAIL і вимоги до коректності.
Target уже рухався; кваліфікація вище прив'язана до exact `86dd75` і автоматично
не переноситься на нові receiver revisions.
