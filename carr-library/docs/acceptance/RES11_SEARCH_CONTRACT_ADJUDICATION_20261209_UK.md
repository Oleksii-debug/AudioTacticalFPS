# RES-11: первинний контракт пошуку та незалежне приймання якості

## Висновок про обсяг

Первинний Plan 6 вимагає тематичного, семантичного й міжмовного **пошуку
джерел** з точними цитатами. Він не вимагає автоматично відкидати кожне
джерело, яке не містить конкретного факту, запитаного у формі питання.
Фактичну підтримку відповіді не можна оголошувати перевіреною; так само її
відсутність не можна самовільно перетворювати на новий обов'язковий
продуктовий блокер для тематичного пошуку.

D12-B окремо вимагає реального погодженого рушія, незалежного корпусу,
метрик релевантності та прийнятих порогів. Ця вимога збережена. У перевірених
первинних документах фінальних числових меж якості не встановлено. Їх
можна конкретизувати незалежним інженерним review **до** створення нового
корпусу та inference; окрему вимогу дозволу власника для цього первинний
контракт не містить.

## Первинні джерела та історія

| Джерело | Точний первинний запис | Що він вимагає |
|---|---|---|
| Авторський опис, §12 | [6daf2668, текст власника від 27.11.2026](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/6daf266846e4b1c546bbe6af655425ba3f613da9/carr-library/docs/OWNER_TECHNICAL_BRIEF_UK.txt) | Пошук слів/фраз, тематичний і семантичний пошук за змістом, міжмовний пошук, Boolean, scope/фільтри, цитати, оригінал і локальне векторне індексування. |
| Перше групування у вісім планів | [1e353b5a, 04.12.2026](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/1e353b5ac876f1984fca710a506f0a246c3457b1/carr-library/docs/RELEASE_PLAN_UK.md) | Для Plan 6 / D12: незалежний набір релевантності, негативні запити, масштаб, усі режими й точний перехід до джерела. |
| Перший робочий розділ Plan 6 | [4dbc6f2a](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/4dbc6f2a08e91e7b628abf9c754747d69c131252/carr-library/docs/RELEASE_PLAN_UK.md) | Позитивні/негативні запити у дослівному, логічному, тематичному, семантичному й міжмовному пошуку; точні сторінки/ревізії та окремий Word/Zotero маршрут. |
| Перше D12-B | [GATES.json у f858a1aa](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/f858a1aa48c2f814a76a2cdd3168e1e61b557399/carr-library/docs/release-control/GATES.json) | «Реальний погоджений MiniLM/локальний рушій на незалежному корпусі, вимір relevance/MRR/recall/precision/false positives, прийняті пороги.» Цей рядок однаковий у первинній і прочитаній поточній v2. |
| Загальне приймання G3 | [acceptance.md на receiver](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/27abb23a768aa4c03cc4b100cb4668fe7a89bed3/carr-library/docs/acceptance.md) | Source integrity, scoped/semantic retrieval, held-out relevance; конкретний source/model/runtime і незалежний review. |

Перевірено також `SEMANTIC_RUNTIME.md`, `scripts/calibrate_retrieval.py`
та історичні `retrieval-independent-final-review.json` і
`retrieval-qualification-summary.json` у `acceptance/res11-20261202/`.
Similarity **0.25** там є виробничою евристикою відбору; `MAX_LOSS=0.05`
прямо названо diagnostic guard. Це не прийняті мінімальні recall/MRR або
максимальний FPR. Історичний independent review перевіряв джерельну
інтеграцію, receipt identity й арифметику; його verdict не приймав загальну
якість або answer verification.

## Що вже доводить справжній модельний прогін

Точний [run 48290860519 / job 148257647830](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48290860519/job/148257647830)
виконав Windows CPU MiniLM на `1b47041eba2482b74e3c1b48f88f49530ecb97cc`.
Модель, дев'ять файлів, `.25`, CPU/2 threads та п'ять незмінених fixture
зафіксовані у первинних JSON. Source checks і paired receipt identity —
PASS/MATCH. Process-scoped Windows firewall перевірено до й після
inference; це доказ примусового обмеження процесу, не вимір нульової
кількості мережевих спроб.

На receiver `27abb23a768aa4c03cc4b100cb4668fe7a89bed3` окремо обчислено SHA256
семи report-bound runtime-модулів та `evaluate_retrieval.py`. **Усі вісім
збігаються з primary report.** Модулі: `application`, `search.thematic`,
`semantic`, `semantic_cache`, `search.semantic_windows`,
`search.semantic_prominence`, `search.semantic_numeric`. Отже для цього
receiver ранжування не потрібно повторно вимірювати лише через інший Git
head. Новий незалежний корпус, навпаки, потребує власного inference.

| Незмінений корпус / вісь | Позитивні | Негативні | Recall@5 | MRR@5 | P@5 | nDCG@5 | Негативні з результатами |
|---|---:|---:|---:|---:|---:|---:|---:|
| Початковий gold | 18 | 6 | 1 | 1 | .600 | 1 | 4/6 |
| Morphology / topic | 16 | 8 | .96875 | 1 | .775 | .970268 | 2/8 |
| Morphology / answer | 8 | 16 | .875 | .8125 | .275 | .797902 | 10/16 |
| Frozen editions / topic | 20 | 4 | .5875 | 1 | .470 | .609425 | 0/4 |
| Frozen editions / answer | 16 | 8 | 1 | .95 | .200 | .961678 | 4/8 |

`analyze_retrieval_intents.py` і `compare_axes` незалежно перевірили
незмінність paired rankings. Morphology answer FPR 10/16 складається з
**8/8 тематичних запитів без запитаного факту + 2/8 нетематичних**.
Frozen answer FPR 4/8 складається з **4/4 тематичних без факту + 0/4
нетематичних**. Перші складові є обмеженням answer-support, а не доказом
помилки тематичного відбору. Другі — справжні topical false positives.
Початковий gold 4/6 також не можна списати лише на різницю цих осей.

P@5=.2 у frozen answer є його максимумом: кожний позитивний запит має
рівно одне gold-видання. Необхідно показувати знаменник і можливий
максимум; низьке абсолютне число саме по собі не встановлює FAIL.
Наявність правильного першого результату також не усуває нерелевантних
результатів далі у списку.

#3606 тільки переупорядковує вже допущені semantic candidates через
lexical corroboration. Він не може змінити query-level FPR, визначений як
наявність будь-якого результату. Підстави додавати новий answer-filtering
механізм лише заради D12-B у первинному контракті не знайдено.

## Незалежність старих labels

- [PR #2916](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2916)
  зафіксував три файли frozen-edition корпусу в
  `85f98b1628ae0b8cb737e27a1675b5e3462b9f81` о 03:24:53 UTC 07.12;
  перший зафіксований [модельний run 47742482321](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47742482321)
  почався о 03:27:11 UTC. Автор заявив створення до результатів #2912.
  PR містить 13 static authoring checks, але не повне незалежне semantic
  adjudication усіх query/document pairs.
- [PR #2408](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2408)
  зафіксував morphology корпус у `cdeb86c181bc3c26eb38f100f5c5d91585d28a96`
  до inference; сам опис прямо каже `Not an externally reviewed gold set`.
- [PR #430](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/430)
  містив початковий synthetic gold до MiniLM execution; source/phrase
  перевірки не були незалежним прийманням усіх relevance labels.

Часова незмінність файлів і незалежна перевірка арифметики не тотожні
незалежній перевірці значення міток. Підготовлено окремий packet: усі
**60 документів і 72 запити** трьох корпусів, без gold labels і model
rankings. Незалежний reviewer читає тільки packet і первинний контракт.
Йому вже були відомі агрегати попередніх прогонів, тому цей review чесно
називається independent, **не fully blind**. Оригінальні gold-файли не
редагуються. Повний [review](res11-topic-prospective-20261209/existing-topic-adjudication-review.json),
його [точний вхід](res11-topic-prospective-20261209/existing-topic-adjudication-input.json)
та [незалежне зіставлення з початковими мітками](res11-topic-prospective-20261209/existing-topic-label-comparison.json)
збережено. Reviewer не читав gold або returned rankings. Після завершення
review їх зіставив окремий виконавець:

| Корпус | Повний збіг gold із clear-topic set | Gold містить context-only мітки | Негативні, підтверджені як нетематичні |
|---|---:|---:|---:|
| Початковий gold | 24/24 | 0/24 | 6/6; кандидат повернув результати на 4 |
| Morphology / topic | 16/24 | 8/24 | 8/8; кандидат повернув результати на 2 |
| Frozen editions / topic | 4/24 | 20/24 | 4/4; кандидат не повернув результатів |

Жодного clear-topic ID початкові gold не пропустили; жодний початковий
gold ID не опинився поза `clear` або `context-only`. Проте це не робить
весь context релевантним вузькому запиту. У morphology пряме повідомлення
про незаписаний pH/писаря/рівень тиску є корисною інформацією про предмет.
У frozen editions запити про архітектора, зарплату й широту мають тільки
контекст про той самий об'єкт — значення binary topical label лишається
неоднозначним без визначення ширини теми. Початкові gold **не змінено** й
нових метрик на перекласифікованих labels не оголошено. Зокрема gold FPR
4/6 і morphology topical FPR 2/8 не можна усунути поясненням про різницю
topic/answer. Це справжні несприятливі спостереження.

Навіть новий review старих міток не робить вже розкритий корпус знову
prospective. За відсутності раніше прийнятих числових меж не можна
вибрати числа після перегляду цих результатів і назвати це первинним
незалежним прийманням.

## Конкретне наступне приймання без розширення ТЗ

Підготовлено [protocol.json](res11-topic-prospective-20261209/protocol.json)
для нового UK/EN source-discovery корпусу. Незалежний reviewer прийняв
точні 12 239 байтів протоколу, SHA256
`e7f1bb2efee36f133fd6966f6b8bbe2897ca49a30a45b67f031a9ceb7a822ba0`,
**до authoring**. Його [окремий review receipt](res11-topic-prospective-20261209/protocol-review-candidate-convergence.json)
фіксує обсяг і рішення; початкові байти proposal не переписано.
Це не нова owner-approval процедура і не приймання ще не виміряної якості.
Новий корпус створюється тільки після публікації цього freeze; inference
додатково чекає двох незалежних labels і повного frozen manifest.

Протокол фіксує 64 документи, 80 різних information needs, незмінний
approved MiniLM/.25/k5, точні quotas мов, same/cross-language й кількості
релевантних джерел. На кожну мову: 20 позитивних — по п'ять у чотирьох
комбінаціях `1–2 / 3–5 relevant` × `same / cross-language`; 20 негативних —
10 near-domain і 10 unrelated. Два незалежні label reviewers формують
повні мітки до inference. Розбіжності й остаточні SHA зберігаються.

Запропоновані числові межі спираються на користувацьке завдання швидко
знайти корисні джерела в перших п'яти рядках, а не на потребу отримати
PASS від старих fixture. Окремі мовні й near-domain межі не дозволяють
замаскувати невдалу українську чи складні негативні випадки великою
кількістю легких англійських прикладів. Абсолютний P@5 gate застосовується
до наперед визначеної multi-source strata, де його максимум достатній;
для всіх запитів сирий P@5 і його maximum усе одно публікуються.

Наявні evaluator, model acquisition, Windows source runtime, firewall і
receipt verifier повторно використовуються. Новий рушій, default,
calibration sweep, application build/install не потрібні. Після першого
прогону всі gates перевіряються незалежно; несприятливі результати не
видаляються й корпус не підлаштовується. PASS такого scope може закрити
саме прийнятий D12-B UK/EN source-discovery критерій за exact dependency
comparison. Він не закриває Word/Zotero, весь Plan 6, installed release
або автоматичну перевірку відповіді.
