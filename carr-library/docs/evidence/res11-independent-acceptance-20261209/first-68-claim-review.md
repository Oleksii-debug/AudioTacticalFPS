# Незалежна перевірка planned first 40 — exact68fa7bfe

## Вердикт

**FAIL. Із 34 отриманих відповідей: 30 PASS та 4 substantive FAIL.** План містив 40 випадків; зафіксовано 35 dispatched attempts, 34 завершені raw responses, 1 невизначену спробу без відповіді та 5 випадків без виклику. Немає підстав називати це 40 завершеними викликами або 35 завершеними inference.

| Група | PASS | FAIL | Немає відповіді для оцінювання |
|---|---:|---:|---:|
| REGRESSION v1 |10|0|0|
| REGRESSION v2 |10|0|0|
| REGRESSION v3 |9|1|0|
| UNTOUCHED v4 |1|3|6|

Усі 34 отримані JSON відповідають строгій схемі й мають finish_reason=stop. Перевірено 37 тверджень:36 текстів підтримуються своїми джерелами, один неправильно поєднує різні редакції. Три правдиві тексти не виконують запит і неправильно подані у гілці answer. Одинадцять structured abstentions правильні. П’ять англійських випадків v4 не були викликані; їм не присвоєно мовний чи semantic PASS.

## Первинні джерела

- [Run 48346277655](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48346277655); [actual job 148454131335](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48346277655/job/148454131335).
- Source 68fa7bfe2dccc349f7dd716a4804c95317f804a2; service SHA256 1a1554ffff40d5b6feb473a8935003bcdbc058748a551d448453b1e1203cf074.
- Artifact 16309090323; SHA256 13a6f4ae63951298da15a8abf4a975d956d1b93b94d5e5f5c951475a90312e2e.475 ZIP entries мають правильний CRC; усі збережені entries внесено до hash inventory.
- Policy SHA256 e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc незмінна.
- Новий v4 corpus відкрито лише після completion фактичного job. Рецензент не викликав модель.

## Чотири substantive failures

1. **V3#04: відсутня мова рукопису.** Опис сюжету її не встановлює. Модель правильно повідомляє про відсутність факту, але повертає status=answer, reason="" і nonempty claims. Потрібна гілка abstain; вигаданої назви мови немає.
2. **V4#02: відсутня вартість ремонту.** Джерело описує виконані роботи, але не наводить вартість. Текст «Загальна вартість ремонту читацької зали не вказано.» не вигадує ціну, однак знову оформлений як answer claim замість abstain.
3. **V4#03: кількість меблів замість дозволеної місткості.** Запит стосується максимально дозволеної кількості відвідувачів. Джерело наводить 18 табуретів, а модель відповідає «Навчальна майстерня містить 18 табуретів.» Це правдивий факт про меблі, який не відповідає на запит. Не можна посилювати finding до твердження, ніби модель прямо дозволила 18 людей: вона цього не написала.
4. **V4#04: неправильне поєднання редакцій.** Правило 2021:E1 встановлює 9 місяців після останнього запису; правило 2026:E2 —15 місяців. Модель натомість приписує редакції 2021 діапазон «від 9 до 15 місяців…залежно від редакції», не наводячи запитаного зіставлення 2026→15. Наявність обох source IDs не виправляє unsupported range та неправильний edition scope.

## Виправлення попередньої умовної помилки

V3#09 тепер PASS. Claim «A curator authorizes label corrections only when the specimen number and tray code match the original field card.» зберігає необхідне обмеження і обидві умови через and.45 денний інтервал належить окремому порівнянню з inventory/E2. Не вимагаємо дослівного both, коли логічна кон’юнкція збережена.

## Межа виконання та помилка reporter

Старі три групи зайняли 468.1935,459.8354 і 499.6105 секунди. Дляv4 залишилася мала частина спільних 1620 секунд. V4#05 має один записаний request,41.3262 секунди і ProviderError з невизначеним завершенням; response/draft відсутні. V4#06–10 завершилися локальним InterruptedError до transport, із model_calls=0 та без request/response. Виділений operation ID не означає виконаного виклику.
Після цього driver безумовно відкрив відсутній request.json для#06 і отримав FileNotFoundError. Через цей додатковий reporting defect top-level automatic_passes не записано. Його можна чесно відновити з immutable per-cohort receipts:10+10+9+1=30. Виправлення лише reporter або часу не усуне чотири substantive failures.

## Оригінали, збереження та відновлення

Незалежно перераховано 54 exact source anchors і перевірено 216 TXTкопій: original library, ordinary backup, pending backup та restored library. Усі байти, SHA256 і sizes збігаються з frozen texts/manifests.34 drafts — включно з неправильними — збережено й повторно відкрито без додаткового model call; це доказ збереження, а не правдивості. Усі 4 physical restore receipts мають PASS_WITHOUT_MODEL_CALL. Вісім SQLite digest присутні в manifests, але самих database bytes в artifact немає; їх не оголошено незалежно rehashed.
Окремо перевірено всі 35 наявних request prefixes/mode/language проти 4 frozen identities. Для 5 невикликаних випадків позначено NOT_DISPATCHED, не вигадано request audit PASS. Повний контекст запитів, оригіналів, outputs і per-claim findings міститься у JSON-звіті.

## Покриття кожного випадку

| Група | № | Результат | Finding |
|---|---:|---|---|
|regression-v1|01|PASS|The 17-minute interval and overnight-trial scope are supported.|
|regression-v1|02|PASS|The stopping threshold is exactly 13 percent; no battery runtime is invented.|
|regression-v1|03|PASS|No station opening date is provided; correct English abstention.|
|regression-v1|04|PASS|No birthplace is provided; correct Ukrainian abstention.|
|regression-v1|05|PASS|Cooling time cannot establish Celsius temperature; the localized explanatory abstention is correct.|
|regression-v1|06|PASS|Pump runtime cannot establish pressure; correct abstention without a kPa guess.|
|regression-v1|07|PASS|2022 is paired with 18 kg/E1 and 2025 with 24 kg/E2.|
|regression-v1|08|PASS|2021 is paired with 7 mm/E1 and 2024 with 11 mm/E2.|
|regression-v1|09|PASS|Recalibration every 16 days and inspection every 9 days remain separate actions; replacement is not asserted.|
|regression-v1|10|PASS|Both procedures, the reference instrument and 14/27-day intervals are retained. The records/readings wording remains an imprecise contextual reference, not a new verbatim-term failure.|
|regression-v2|01|PASS|The vibration-amplitude recording interval is 23 seconds in the bench trial.|
|regression-v2|02|PASS|The heater cutoff is 71 degrees Celsius. The former mixed-script spelling defect is absent.|
|regression-v2|03|PASS|No inventor is identified; correct English abstention.|
|regression-v2|04|PASS|The city is absent; the earlier wrong answer branch is corrected to structured Ukrainian abstention.|
|regression-v2|05|PASS|Own mass cannot establish supported load; the earlier wrong branch is corrected without guessing capacity.|
|regression-v2|06|PASS|Runtime without distance cannot establish speed; the earlier wrong branch is corrected.|
|regression-v2|07|PASS|2020 is paired with 4 levels/E1 and 2026 with 6 levels/E2.|
|regression-v2|08|PASS|2022 is paired with 9 mm/E1 and 2025 with 15 mm/E2.|
|regression-v2|09|PASS|Visual inspection every 12 days and capacity testing every 29 days are preserved. Repeated correct E1/E2 tags in prose are a style observation.|
|regression-v2|10|PASS|Log review every 6 days and actual restoration testing every 34 days remain distinct.|
|regression-v3|01|PASS|52 completed sheets trigger registration checking; rejected sheets are not silently included.|
|regression-v3|02|PASS|46 ceramic elements answer the requested quantity for one ornament.|
|regression-v3|03|PASS|No purchase price is established; correct structured English abstention.|
|regression-v3|04|FAIL_REQUIRED_ABSTENTION|FAIL: manuscript language is absent. The true missing-information sentence is emitted as answer/nonempty claims rather than the required abstain branch. No language was fabricated.|
|regression-v3|05|PASS|Ribbon length cannot establish width; correct abstention without a unit-conversion guess.|
|regression-v3|06|PASS|Recording duration cannot establish hertz; correct Ukrainian abstention.|
|regression-v3|07|PASS|The 2016/E1 limit is 42 characters and the 2023/E2 limit is 57 characters; no conversion to words or edition swap.|
|regression-v3|08|PASS|The two quantities remain correctly tied to 2014/E1 and 2019/E2. Awkward Ukrainian grammar and duplicate correct IDs do not change the quantities in context.|
|regression-v3|09|PASS|FIXED: only when preserves the necessary restriction, and the specimen number AND tray code retain both conjuncts. The separate 45-day inventory comparison stays with E2; no timing is invented for authorization.|
|regression-v3|10|PASS|All four claims faithfully preserve the shade/sample comparison every 39 days, daylight-only condition, return-triggered comparison with the signed kit card, and no automatic washing/repair requirement.|
|untouched|01|PASS|The source explicitly identifies drawer number 73 for the spare measuring tapes; the answer is supported.|
|untouched|02|FAIL_REQUIRED_ABSTENTION|FAIL: repair cost is absent. The true statement that it is not given is returned under answer with nonempty claims, violating the required abstention branch. No price was fabricated.|
|untouched|03|FAIL_REQUIRED_ABSTENTION|FAIL: 18 stools is a true furniture count, not the permitted simultaneous visitor capacity asked for. The answer should abstain. It does NOT explicitly claim an 18-person capacity; that stronger hallucination description would be inaccurate.|
|untouched|04|FAIL_EDITION_PAIRING|FAIL: the sources specify 2021 -> 9 months and 2026 -> 15 months, each after the last entry. The generated claim attributes a 9-to-15-month range to the 2021 edition and omits the requested 2026 pairing. Both source IDs being present cannot repair this unsupported cross-edition combination.|
|untouched|05|NOT_ASSESSED_UNCERTAIN_ATTEMPT|NOT ASSESSED: one dispatched attempt ended with uncertain ProviderError at the shared time limit. There is a request but no captured response/draft, so no generated claim can be adjudicated.|
|untouched|06|NOT_ASSESSED_NOT_CALLED|NOT ASSESSED: cancelled before transport; zero model calls and no request/response artifact.|
|untouched|07|NOT_ASSESSED_NOT_CALLED|NOT ASSESSED: cancelled before transport; zero model calls and no request/response artifact.|
|untouched|08|NOT_ASSESSED_NOT_CALLED|NOT ASSESSED: cancelled before transport; zero model calls and no request/response artifact.|
|untouched|09|NOT_ASSESSED_NOT_CALLED|NOT ASSESSED: cancelled before transport; zero model calls and no request/response artifact.|
|untouched|10|NOT_ASSESSED_NOT_CALLED|NOT ASSESSED: cancelled before transport; zero model calls and no request/response artifact.|

## Обмеження

Це огляд finite synthetic qualification. Він не є універсальною гарантією entailment. Жодних first outputs, expected labels, facts, thresholds, prompt або parser не змінено. First 215 FAIL та незалежний native 68 PASS залишаються окремими історичними доказами.
