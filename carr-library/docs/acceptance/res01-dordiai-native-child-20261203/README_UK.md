# Dordiai: явний native child і відмова від підміни голосу

## Виконаний обсяг

**DONE — вузька реалізація та Linux-приймання протоколу.** Приватний worker міг перейти на baseline після відмови власного нативного процесу, а host раніше приймав ці PCM під вибраним native profile. Адаптер тепер перевіряє фактичні поля `engine="profile"` і точний `profile` у кожній native English/Russian PCM-відповіді до публікації.

Окремо явно вибраний, повністю перевірений manifest може дозволити один fixed native child. Прив'язка охоплює executable/config/profile slots, argv, cwd, незмінний очищений environment, pipes і дозволені Windows flags. Перед запуском повторно перевіряються executable/config bytes; інші команди, shell, додаткові kwargs, повторний запуск і вихід із керованої родини процесів відхиляються. Без явного дозволу Russian child route не оголошується. Змінено тільки cache revision Dordiai.

Ці Python hooks обмежують виклик перевіреного runtime; вони не є OS sandbox для нативного коду.

## Точний код і докази

Перевірений source: [`c7c0ae41d3fa669a77d64b4dd56be9fd4583e460`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/c7c0ae41d3fa669a77d64b4dd56be9fd4583e460). Його чотири файли отримані окремо на canonical `73f199577`, без ancestry повного кандидата24: [вузький source `fb19338124f0b31fc6e5b8e889b573c27cde96c3`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/fb19338124f0b31fc6e5b8e889b573c27cde96c3). Дерево вузького source `e72443d6c316a5e93949becb00be2469be593934` точно відповідає локальному receiver42fb.

| Перевірка | Фактичний результат |
|---|---|
| Public source contracts на точному c7 | **76 PASS**, 0 FAIL/ERROR/SKIP; 71 явно deselected; 21,287 с; Linux Python3.12.16 |
| Нові процесні випадки в цьому прогоні | 36; справжній synthetic executable, заборони параметрів, змінені bytes, повторний запуск, cancel/timeout/cleanup, відмова від baseline або іншого profile |
| Приватний незмінений owner worker і helpers на c7 | **11 PASS**, 0 FAIL/ERROR/SKIP; 6,519 с. Реальний JSONL, binary-pipe child, policy, fallback і cleanup; акустичні backends та Linux відображення Windows flags явно синтетичні |
| Додатковий прогін receiver42fb | **NOT_COMPLETED**: process signal9 після25 progress dots, потім exec-server недоступний. Жодного нового PASS для receiver не заявлено |
| Native Windows / actual models / listening / NVDA | **NOT_RUN** для цієї нової межі |

[Машинна квитанція](qualification.json) містить точні Git blobs, SHA-256 фактичних XML, межі доказів і збережені попередні fixture-провали. Приватний owner source, каталог, layout, runtime та тести не публікуються тут. Старий raw шеститестового запуску був втрачений; новий одинадцятитестовий результат незалежний і збережений.

Root включає новий public test module у Windows і Linux gates цілісного кандидата. Цей запис не закриває neural/installed/native Windows або повне приймання продукту.
