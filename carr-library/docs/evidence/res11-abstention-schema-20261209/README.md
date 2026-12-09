# Узгодження граматики відмови та парсера /4

## Прийнятий обсяг

`SOURCE_READY`: виправлена конкретна суперечність між constrained decode та
звичайним парсером research answer/summary. **D12-B і цілий План 6 залишаються
`IN_PROGRESS`.** Нову модельну кваліфікацію не запускали; якість відповідей цими
перевірками не встановлена.

Опублікований код: [`149dafac4ee51d505626a31768fe6b14a461289c`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/149dafac4ee51d505626a31768fe6b14a461289c).
Локальний перевірений код: `97f12cf3741e0c20888c9916a0b12c7494d67904`.
Обидва мають **однакове дерево** `1eac2cf406c29cf8b0a590eb7a351d41173429c1`
на базі `0aabd47d669eb08b510648dc3fe7056c9815f007` існуючої answer-гілки #3668.
Чотири змінені файли та native runtime прив'язані в `provenance.json`.

## Причина і зміна

У первинному [first70 run 48391975356](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48391975356)
випадки `v1/case-06` і `v3/case-05` повернули `status=abstain` з
`sufficient=true` у всіх пунктах. Стара grammar /3 допускала такі об'єкти,
а звичайний парсер правильно відхиляв суперечливий статус. Обидві відмови
відтворені на незмінених первинних envelopes.

У /4 гілка answer має непорожній checklist лише з `sufficient=true`,
а abstain — непорожній checklist лише з `sufficient=false`. Prompt прямо
вимагає вирішити достатність **усіх** запитаних частин до першого пункту.
У відмові перелічуються лише відсутні частини; підтримані частини до неї
не додаються. Парсер незалежно перевіряє той самий інваріант.

Schema і prompt входять у fingerprint запиту. Версія wire та campaign binding
одночасно змінені на /4. Попередній consent не дозволяє новий dispatch.
Формат збережених нотаток `/1` не змінений: раніше прийняті abstention drafts,
зокрема утворені з mixed true/false assessment у /3, зберігають звичайне
відкриття, backup і restore без виклику моделі.

Довільний mixed checklist у новому wire більше не приймається. Це свідома
межа протоколу /4, а не переоцінка чи міграція старих нотаток. Multi-source
coverage, provider, UI, source membership, request/output limits та пороги
якості не змінені.

## Межа граматики

У pinned llama.cpp b6000 `contains/minContains` не підтримуються; tuple items
мають фіксовану довжину. Точний union для mixed boolean списку довжини 1–8,
який гарантує принаймні один false без `$ref`, потребує 36 tuple-гілок і
204 повторень item schema. Уже для одного source/одного span лише ці item
objects займають щонайменше **36 × 373 + 168 × 359 = 73 740 B**, без будь-якої
array/union/root overhead, понад чинний ліміт schema 65 536 B.
`schema-size-bound.json` містить точні item objects і обрахунок; їх повторно
створює `prepare_proof.py`. Наявну заборону `$`-ключів та ліміт збережено.

Оскільки assessment передує status, перший true тепер обирає answer-гілку
і виключає пізнішу відмову. Prompt явно наказує визначити загальну достатність
до checklist. Це компроміс constrained generation, який потребує нової
справжньої кваліфікації: grammar proof доводить узгодженість формату, але
не доводить правильність вибору моделі.

## Перевірки

| Перевірка | Результат | Первинний запис |
| --- | --- | --- |
| Три цільові модулі research | 189 passed, 13.45 s | `targeted-tests.log`, `targeted-tests.xml` |
| Native b6000 grammar | 206/206 очікуваних рішень, stderr порожній | `native-results.jsonl`, `native-stderr.log` |
| Синтетичний parser matrix: en/uk × answer/summary × old/new protocol | 64/64 очікуваних рішень | `synthetic-parser-results.json` |
| Первинні 70 outputs під первинною grammar /3 | 70 grammar-valid; старий парсер приймає 68, відхиляє саме 2 суперечності | `original70-replay.json` |
| Ті самі незмінені /3 outputs під новим wire | 0/70 прийнято: новий wire вимагає /4 | `original70-replay.json` |
| Дві окремі діагностичні копії суперечливих outputs зі зміненою лише версією | Нова grammar відхиляє саму суперечливу гілку; це не model outputs | `native-results.jsonl` |
| 280 первинних artifact members і 7 ZIP | SHA-256 до/після однакові | `original-file-hashes.json`, `summary.json` |
| Frozen campaign-v7 | Байти незмінені; новий loader відхиляє старий wire | `campaign-compatibility.json` |

Native proof містить 64 синтетичні випадки, 70 первинних outputs під /3,
70 тих самих outputs під /4 та 2 явно позначені діагностичні копії.
Синтетичні випадки включають supported answers, missing-only abstentions,
all-true+abstain, обидва порядки mixed checklist, false+answer та межу 8 пунктів.
Рішення parser/grammar не є оцінкою правдивості синтетичної prose.

Нативний C++ validator використовує точний JSON-schema converter із commit
`4762ad7316dcdec20016ab5985fb46a27902204d` та `libllama.so` з перевіреного
офіційного b6000 Ubuntu runtime. Три string helpers дослівно виділені з того
самого `common.cpp`. `llama_grammar_accept_str` споживає реальні UTF-8 bytes;
успіх вимагає завершеного grammar stack. Vocab/model не завантажуються.
Хеші runtime ZIP, library, converter, helpers, native inputs і outputs
збережені в `provenance.json`.

## Повторення перевірки

Потрібні checkout цього коду, checkout llama.cpp commit вище, розпакований
офіційний runtime з `provenance.json` та незмінені сім cohort artifacts
первинного run, названі `v1.zip` … `v7.zip`. Їхні очікувані SHA-256 є в
`summary.json`. Приклад із carr-library як поточною директорією:

```bash
proof=docs/evidence/res11-abstention-schema-20261209
bash "$proof/build_native_proof.sh" /path/to/llama-source /path/to/runtime/build/bin /path/to/proof-output
PYTHONPATH=src:. python "$proof/prepare_proof.py" .. /path/to/original-cohort-zips /path/to/proof-output
/path/to/proof-output/validate_schema /path/to/proof-output/native-cases.json
python -m pytest -q tests/research/test_local_answers.py tests/research/test_local_answer_qualification.py tests/research/test_research_answer_campaign.py --disable-warnings --maxfail=1
```

`prepare_proof.py` лише читає frozen ZIP members, перевіряє справжню відповідність
старих prompts/schema джерелу `0aabd47`, запускає старий/новий парсери і створює
окремі входи для native validator. Первинні ZIP та reports не редагує.

Первинний автоматичний результат **58/70** залишається незмінним; усі 12
невдалих випадків збережені у `summary.json`. Дві parser-суперечності не
перекласифіковані як якісні відповіді. Наступний крок власника існуючої #3668:
прийняти source donor і підготувати нову заздалегідь frozen та approved /4
campaign, зберігаючи регресії і вимоги незалежної перевірки. Нової inference
campaign ця зміна не запускає.
