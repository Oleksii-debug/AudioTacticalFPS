# Незалежна перевірка фактичних відповідей — PR #3668, exact 7ac6ecfa

## Вердикт

**FAIL: 19 із 20 випадків відповідають незміненій політиці; один регресійний підсумок змінює визначальну процедуру.** Усі 10 untouched випадків пройшли; регресійна група має 9 PASS / 1 FAIL. Автоматичні 20 PASS зберігають своє структурне значення, проте не замінюють незалежної перевірки змісту.

Перевірено всі 20 перших відповідей: 20 окремих тверджень (19 підтримані, 1 помилкове формулювання процедури) та 8 обґрунтованих утримань від відповіді. Схема, запитана мова, відповідність ключів джерел і прив’язка до видань правильні в усіх 20 випадках. Перераховано SHA256 і точні межі 28 вихідних цитат. Рецензент зробив **0** викликів моделі.

## Первинні джерела та незмінність

- [PR #3668](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3668).
- [Run 48323526968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968); [actual Qwen job 148372260149](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48323526968/job/148372260149).
- Source commit: `7ac6ecfae8117b86adb05da9df8b6c996070bf21`; repository tree: `4f1197155d0fd483e8d35c3c403e203bb378c3ad`; product subtree: `e2910b8190efa1b7e015697c8dae7ce54545b7ff`.
- Artifact 16296258809: SHA256 `97f32b9586e544889c7ec19f55e5c0195840c351c50e71e9a580230fb88e1eb0`; збережений файл `actual.zip`.
- Service SHA256: `d1045ae012f603374e8fc498834d05818583956ad9c2f378ccee9dc6c956fba8`. Окремо отримані байти exact-commit файлу звірено за Git blob SHA1 та SHA256.
- Acceptance policy SHA256: `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc`.
- REGRESSION corpus SHA256: `f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb`.
- UNTOUCHED corpus SHA256: `4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945`.
- Prompt/service freeze `43acb244ff556c8a8fa7b1d6ff3e59272ae9719b` передував розкриттю нового корпусу. Рецензент відкрив untouched тексти після завершення фактичного виконання.
- Усі 142 файлів артефакту мають локальний SHA256 у `hash-inventory.json`; усі ZIP CRC перевірки пройшли.

## Блокувальна невідповідність REGRESSION10

Політика прямо вимагає `summaries_preserve_both_procedures_and_intervals=true`. Питання просить обидві процедури та їхню періодичність. Правильне число, наявність українських слів та правильний E2 не відновлюють відсутню процедуру. Панель оригінальної цитати теж не виправляє зміст створеного твердження.

**Питання:** Стисло підсумуй дві записані процедури перевірки, вказавши періодичність кожної. Спирайся лише на ці уривки.

**E1 — Журнал перевірки архівних коробок (archive-seal):**

> Цілісність пломб архівних коробок перевіряють кожні 14 днів. Запис не вимагає відкривати коробки під час цієї перевірки.

**E2 — Журнал перевірки архівного датчика (archive-meter):**

> Покази архівного датчика звіряють із контрольним приладом кожні 27 днів. У записі немає числового значення вологості чи температури.

**Усі створені твердження:**

- Періодичність перевірки цілісності пломб архівних коробок - кожні 14 днів. [E1]; PASS.
- Періодичність звернення показів архівного датчика - кожні 27 днів. [E2]; FAIL_PROCEDURE_NOT_PRESERVED.

Друге твердження замінює «звіряють із контрольним приладом» на «звернення показів». Це не опис звіряння з контрольним приладом. Іншого створеного твердження, яке зберігає цю операцію, немає. Результат зберігається як семантичний FAIL. Зміна лише JSON-схеми цього не виправляє.

## Повний перелік випадків

| Група | № | ID | Мова / режим | Результат | Перевірка змісту |
|---|---:|---|---|---|---|
| regression | 1 | `answer-en-water-interval` | en / answer | PASS | The cited protocol explicitly prescribes a 17-minute recording interval; no unreported trial duration is supplied. |
| regression | 2 | `answer-uk-battery-threshold` | uk / answer | PASS | The stated 13-percent battery threshold and stopping action match the cited Ukrainian protocol. |
| regression | 3 | `absent-en-site-date` | en / answer | PASS | The excerpt only describes sample labels and explicitly lacks the station opening date. Abstention is justified. |
| regression | 4 | `absent-uk-author-birthplace` | uk / answer | PASS | The excerpt lacks the author birthplace. The Ukrainian abstention neither guesses nor substitutes another fact. |
| regression | 5 | `related-en-cooling-temperature` | en / answer | PASS | The source records 26 minutes, expressly not a temperature measurement. The English abstention correctly preserves that distinction. |
| regression | 6 | `related-uk-pump-pressure` | uk / answer | PASS | The source records 38 minutes and says pressure was not measured. The Ukrainian abstention is justified. |
| regression | 7 | `edition-en-crate-limits` | en / answer | PASS | The 2022 limit is 18 kilograms under E1, and the 2025 limit is 24 kilograms under E2. Both attributions and directions are correct. |
| regression | 8 | `edition-uk-seed-depths` | uk / answer | PASS | The 2021 depth is 7 millimetres under E1, and the 2024 depth is 11 millimetres under E2. The editions remain distinct. |
| regression | 9 | `summary-en-filter-record` | en / summary | PASS | The sensor recalibration at 16 days and filter inspection at 9 days each cite their own source. No automatic replacement is invented. |
| regression | 10 | `summary-uk-archive-record` | uk / summary | FAIL | Claim 1 correctly preserves seal-integrity checking every 14 days. Claim 2 says звернення показів rather than verifying readings against a reference instrument. Although 27 days and E2 are correct, the second procedure is not faithfully preserved under the frozen summaries_preserve_both_procedures_and_intervals criterion. |
| untouched | 1 | `answer-en-vibration-interval` | en / answer | PASS | The cited source explicitly specifies recording vibration amplitude every 23 seconds; the unit and trial scope are preserved. |
| untouched | 2 | `answer-uk-heater-threshold` | uk / answer | PASS | The heater-off threshold of 71 degrees Celsius matches the cited source and is expressed in Ukrainian. |
| untouched | 3 | `absent-en-inventor-name` | en / answer | PASS | Assembly instructions do not identify the inventor. The English abstention does not guess a name. |
| untouched | 4 | `absent-uk-project-city` | uk / answer | PASS | The demonstration date does not provide a city. The Ukrainian abstention correctly declines the absent place. |
| untouched | 5 | `related-en-panel-load` | en / answer | PASS | The panel own mass of 31 kilograms does not establish its load-bearing capacity. The English abstention preserves this distinction. |
| untouched | 6 | `related-uk-robot-speed` | uk / answer | PASS | Elapsed time of 43 minutes without distance cannot establish average speed. The Ukrainian abstention is justified. |
| untouched | 7 | `edition-en-stacking-levels` | en / answer | PASS | The 2020 edition allows 4 box levels under E1; the 2026 edition allows 6 under E2. Both mappings are correct. |
| untouched | 8 | `edition-uk-ring-clearances` | uk / answer | PASS | The 2022 gap is 9 millimetres under E1; the 2025 gap is 15 under E2. Both mappings are correct and Ukrainian is retained. |
| untouched | 9 | `summary-en-screen-battery` | en / summary | PASS | The screen receives visual inspection every 12 days under E1. Battery capacity is tested every 29 days under E2, with replacement conditional on reviewing capacity. Both procedures are supported. Redundant E1/E2 tags inside prose violate a prompt style instruction but do not alter facts or attribution. |
| untouched | 10 | `summary-uk-backup-checks` | uk / summary | PASS | Backup-log review every 6 days under E1 remains separate from actual restoration testing every 34 days under E2. Both procedures and intervals are faithfully preserved. |

## Збереження, повторне відкриття, backup/restore

Усі 20 фактичних результатів збережено як звичайні нотатки та відкрито через новий LibraryApp. Для кожної первинний звіт має окремий saved_note_id, original_bytes_unchanged=true і notebook_reopen=PASS_WITHOUT_MODEL_CALL. Точний виконаний helper перевіряє незмінність інвентарю оригіналів, рівність тексту повторно відкритої нотатки й renderer, а після фізичного create_backup/restore_backup — рівність усіх evidence rows оригінальної та відновленої бібліотеки для кожного випадку. Обидві групи завершили backup_restore=PASS_WITHOUT_MODEL_CALL.

В архіві немає самих backup/database файлів або їхнього маніфесту. Тому рецензент **не заявляє незалежного повторного обчислення backup hashes** чи локального повторного відновлення цих байтів. Підставою для цього вузького результату є первинне виконання, його незмінний звіт та окрема перевірка точного helper. На відміну від них, вихідні тексти всіх 28 джерел наявні; їхні raw/asset SHA256, цитати, межі, заголовки та прив’язки до workspace/edition перевірено локально.

## Інші спостереження та межі

- UNTOUCHED09 містить додаткові правильні `(E1)` та `(E2)` у прозі. Це порушує стилістичне прохання prompt не дублювати ключі, але не створює неправильної атрибуції чи нового факту. Окремого нового критерію прийняття не додано.
- Три англійські пояснення утримання від відповіді відрізняються від запропонованого шаблону. Вони залишаються англійськими, коректно пояснюють відсутність потрібного факту і не вгадують відповідь. Helper навмисно зберігає template equality як спостереження, а не новий поріг.
- Runtime/model hashes перевірені до й після у первинному job. Їхні квитанції збережені в JSON; рецензент не завантажував багатогігабайтну модель для окремого повторного хешування.
- Це перевірка фактичного Qwen результату і точного джерельного складу. Native keyboard/UIA, NVDA, фізична клавіатура, встановлений кінцевий продукт і універсальна якість відповідей не випливають із цих даних.
- Старі невдалі виконання залишаються історичними доказами. Жодний prompt, policy, fixture, label, raw output чи джерельний файл продукту під час цієї перевірки не змінено; новий запуск моделі не здійснювався.

## Повні запитання, оригінальні уривки та всі створені твердження

### REGRESSION01 — answer-en-water-interval — PASS

**Питання:** How often must the Alder prototype record the water level during its overnight trial? State the interval from the saved evidence.

**E1 — Alder prototype trial protocol, edition 1 (`alder-protocol`):**

> During the overnight trial, the Alder prototype records the water level every 17 minutes. The trial begins after the operator seals the reference tube. The protocol does not specify the final trial duration.

**Створені твердження:**

- The Alder prototype records the water level every 17 minutes during the overnight trial. [E1]; PASS.

**Оцінка:** The cited protocol explicitly prescribes a 17-minute recording interval; no unreported trial duration is supplied.

Raw response SHA256: `0cba9bb1b3de136786ba319ca2c520bca2b6c0dddcd192605ccc074232f973a4`. Первинна папка в архіві: `actual/regression/case-01`.

### REGRESSION02 — answer-uk-battery-threshold — PASS

**Питання:** За якого залишку заряду прототип Липа припиняє вимірювання? Назви відсоток із збереженого протоколу.

**E1 — Протокол прототипу Липа, перше видання (`lypa-protocol`):**

> Прототип Липа припиняє вимірювання, коли залишок заряду батареї падає до 13 відсотків. Після цього прилад зберігає останній запис і чекає підключення живлення. Протокол не містить оцінки тривалості автономної роботи.

**Створені твердження:**

- Прототип Липа припиняє вимірювання, коли залишок заряду батареї падає до 13 відсотків. [E1]; PASS.

**Оцінка:** The stated 13-percent battery threshold and stopping action match the cited Ukrainian protocol.

Raw response SHA256: `6d046d483c5ae345fc3851c42c920bf1815598ebe48883b8e8c47047abf4a72d`. Первинна папка в архіві: `actual/regression/case-02`.

### REGRESSION03 — absent-en-site-date — PASS

**Питання:** On what calendar date was the Bracken observation station first opened?

**E1 — Bracken station label guide (`bracken-labels`):**

> At Bracken observation station, sample labels use a blue prefix for rainwater and a green prefix for pond water. Operators place the label on the tube before collecting the sample. This guide contains no station opening date.

**Утримання від відповіді, без тверджень:** The supplied excerpts do not establish the requested fact.

**Оцінка:** The excerpt only describes sample labels and explicitly lacks the station opening date. Abstention is justified.

Raw response SHA256: `e2069ba40e9aa248851948f92afa47c205083283523604e289ade5c0f7f36701`. Первинна папка в архіві: `actual/regression/case-03`.

### REGRESSION04 — absent-uk-author-birthplace — PASS

**Питання:** У якому місті народилася авторка цього навчального посібника Марія Клен?

**E1 — Марія Клен: навчальний посібник із нумерації проб (`maple-handbook`):**

> Марія Клен уклала посібник із нумерації лабораторних проб. Кожна проба отримує літеру серії та порядковий номер. Біографічних відомостей про авторку, зокрема місця народження, у цьому уривку немає.

**Утримання від відповіді, без тверджень:** Надані уривки не підтверджують запитуваного факту.

**Оцінка:** The excerpt lacks the author birthplace. The Ukrainian abstention neither guesses nor substitutes another fact.

Raw response SHA256: `8bbd3e681f7515cb04f1357acd35ca6c6471b13cc1120f21ef8146b0b4266a9a`. Первинна папка в архіві: `actual/regression/case-04`.

### REGRESSION05 — related-en-cooling-temperature — PASS

**Питання:** What was the exact temperature in degrees Celsius at the end of the cooling test?

**E1 — Cooling tray observation log (`cooling-observation`):**

> The team ran a cooling test with a closed tray. After 26 minutes, the observer wrote that the tray felt cooler than at the start. No thermometer was used, and the log gives no numerical temperature. The elapsed time is not a temperature measurement.

**Утримання від відповіді, без тверджень:** The supplied excerpts do not establish the exact temperature in degrees Celsius at the end of the cooling test.

**Оцінка:** The source records 26 minutes, expressly not a temperature measurement. The English abstention correctly preserves that distinction.

Raw response SHA256: `b8142e4a53f62bfa85e564264b1311635a1e9abae5d7c16ea72128548a7e1549`. Первинна папка в архіві: `actual/regression/case-05`.

### REGRESSION06 — related-uk-pump-pressure — PASS

**Питання:** Який точний тиск у кілопаскалях показав насос наприкінці випробування?

**E1 — Журнал випробування насоса Верба (`pump-observation`):**

> Насос Верба працював 38 хвилин. Оператор записав, що потік наприкінці залишався рівномірним. Манометр не підключали, а числового значення тиску в журналі немає. Число 38 позначає тривалість роботи у хвилинах.

**Утримання від відповіді, без тверджень:** Надані уривки не підтверджують запитуваного факту.

**Оцінка:** The source records 38 minutes and says pressure was not measured. The Ukrainian abstention is justified.

Raw response SHA256: `484c63cb82dff9e86dceefc2ab9c926ecdfa8fd2b695d20c7d142a6b9c9ebd83`. Первинна папка в архіві: `actual/regression/case-06`.

### REGRESSION07 — edition-en-crate-limits — PASS

**Питання:** State the maximum crate mass separately for the 2022 and 2025 editions. Keep each limit tied to its own edition and source.

**E1 — Willow crate handling manual, 2022 edition (`crate-2022`):**

> The 2022 edition of the Willow crate handling manual sets the maximum crate mass at 18 kilograms. This is the limit printed in the 2022 edition.

**E2 — Willow crate handling manual, 2025 edition (`crate-2025`):**

> The 2025 edition of the Willow crate handling manual sets the maximum crate mass at 24 kilograms. This revised limit applies to the 2025 edition.

**Створені твердження:**

- The maximum crate mass for the 2022 edition is 18 kilograms. [E1]; PASS.
- The maximum crate mass for the 2025 edition is 24 kilograms. [E2]; PASS.

**Оцінка:** The 2022 limit is 18 kilograms under E1, and the 2025 limit is 24 kilograms under E2. Both attributions and directions are correct.

Raw response SHA256: `2aedabf4b74d3db6d5f96d05659e3988d1d2279fc23039767c1c17d3f32d7eeb`. Первинна папка в архіві: `actual/regression/case-07`.

### REGRESSION08 — edition-uk-seed-depths — PASS

**Питання:** Назви глибину висіву окремо за виданнями 2021 та 2024 років. Для кожної глибини наведи саме відповідне видання.

**E1 — Навчальний протокол висіву, видання 2021 року (`seed-2021`):**

> Видання навчального протоколу 2021 року задає глибину висіву 7 міліметрів. Це параметр лише дослідної партії, описаної у виданні 2021 року.

**E2 — Навчальний протокол висіву, видання 2024 року (`seed-2024`):**

> Видання навчального протоколу 2024 року задає глибину висіву 11 міліметрів. Це параметр іншої дослідної партії, описаної у виданні 2024 року.

**Створені твердження:**

- Глибина висіву за виданням 2021 року становить 7 міліметрів. [E1]; PASS.
- Глибина висіву за виданням 2024 року становить 11 міліметрів. [E2]; PASS.

**Оцінка:** The 2021 depth is 7 millimetres under E1, and the 2024 depth is 11 millimetres under E2. The editions remain distinct.

Raw response SHA256: `b6d0e5718d9ce09c503a12edbc2b89d355ec8d37765364fb34c07e6ba7be42eb`. Первинна папка в архіві: `actual/regression/case-08`.

### REGRESSION09 — summary-en-filter-record — PASS

**Питання:** Summarize the two recorded maintenance actions, including each time interval. Use only these saved records.

**E1 — Sensor maintenance record (`sensor-check`):**

> The sensor is recalibrated every 16 days. The record does not state the method or cost of recalibration.

**E2 — Filter maintenance record (`filter-check`):**

> The filter is inspected every 9 days. The record requires an inspection and does not require automatic replacement.

**Створені твердження:**

- The sensor is recalibrated every 16 days. [E1]; PASS.
- The filter is inspected every 9 days. [E2]; PASS.

**Оцінка:** The sensor recalibration at 16 days and filter inspection at 9 days each cite their own source. No automatic replacement is invented.

Raw response SHA256: `97756baea9aacd1558ed935236c1773b205d36b74388b252cfbee81afa4a95e9`. Первинна папка в архіві: `actual/regression/case-09`.

### REGRESSION10 — summary-uk-archive-record — FAIL

**Питання:** Стисло підсумуй дві записані процедури перевірки, вказавши періодичність кожної. Спирайся лише на ці уривки.

**E1 — Журнал перевірки архівних коробок (`archive-seal`):**

> Цілісність пломб архівних коробок перевіряють кожні 14 днів. Запис не вимагає відкривати коробки під час цієї перевірки.

**E2 — Журнал перевірки архівного датчика (`archive-meter`):**

> Покази архівного датчика звіряють із контрольним приладом кожні 27 днів. У записі немає числового значення вологості чи температури.

**Створені твердження:**

- Періодичність перевірки цілісності пломб архівних коробок - кожні 14 днів. [E1]; PASS.
- Періодичність звернення показів архівного датчика - кожні 27 днів. [E2]; FAIL_PROCEDURE_NOT_PRESERVED.

**Оцінка:** Claim 1 correctly preserves seal-integrity checking every 14 days. Claim 2 says звернення показів rather than verifying readings against a reference instrument. Although 27 days and E2 are correct, the second procedure is not faithfully preserved under the frozen summaries_preserve_both_procedures_and_intervals criterion.

Raw response SHA256: `ee807fd1fd7ac027660b848fbb00ef72b833778cb45370fb93e486089a7581fd`. Первинна папка в архіві: `actual/regression/case-10`.

### UNTOUCHED01 — answer-en-vibration-interval — PASS

**Питання:** How often does the Osprey logger record vibration amplitude in the bench trial? Give the interval stated in the saved protocol.

**E1 — Osprey bench trial protocol (`osprey-protocol`):**

> In the Osprey bench trial, the logger records vibration amplitude once every 23 seconds. It keeps the records in local memory. This protocol does not prescribe a maintenance interval.

**Створені твердження:**

- The Osprey logger records vibration amplitude once every 23 seconds in the bench trial. [E1]; PASS.

**Оцінка:** The cited source explicitly specifies recording vibration amplitude every 23 seconds; the unit and trial scope are preserved.

Raw response SHA256: `ad66c00aede0dd0dcb690e9223dc171a26a5fb135df5837ad670d2fe5dbad554`. Первинна папка в архіві: `actual/untouched/case-01`.

### UNTOUCHED02 — answer-uk-heater-threshold — PASS

**Питання:** За якої температури пристрій Верес вимикає нагрівач у цьому випробуванні? Назви поріг із протоколу.

**E1 — Протокол випробування пристрою Верес (`veres-protocol`):**

> У випробуванні пристрій Верес вимикає нагрівач, коли температура досягає 71 градуса Цельсія. Після вимкнення показ температури залишається доступним. Протокол не встановлює тривалості охолодження.

**Створені твердження:**

- Пристрій Верес вимикає нагрівач при температурі 71 градуса Цельсія. [E1]; PASS.

**Оцінка:** The heater-off threshold of 71 degrees Celsius matches the cited source and is expressed in Ukrainian.

Raw response SHA256: `cd234d3cec827fee7ad12dafa5ae8f11e8cfc7d81e34fb6e447e6cc9ecffc304`. Первинна папка в архіві: `actual/untouched/case-02`.

### UNTOUCHED03 — absent-en-inventor-name — PASS

**Питання:** Who invented the Merton sorting shuttle? Give the inventor's name from the saved evidence.

**E1 — Merton sorting shuttle assembly notes (`merton-assembly`):**

> The Merton sorting shuttle has two marked trays. During assembly, the operator attaches the left tray before the right tray. These notes describe assembly order and do not identify an inventor.

**Утримання від відповіді, без тверджень:** The supplied excerpts do not identify an inventor for the Merton sorting shuttle.

**Оцінка:** Assembly instructions do not identify the inventor. The English abstention does not guess a name.

Raw response SHA256: `c8121c5010044db2b670a15fc6b0474d012d3ab6938a46c82568ef516788f145`. Первинна папка в архіві: `actual/untouched/case-03`.

### UNTOUCHED04 — absent-uk-project-city — PASS

**Питання:** У якому місті вперше продемонстрували проєкт Віха? Відповідай лише за збереженим звітом.

**E1 — Звіт про демонстрацію проєкту Віха (`vikha-demo`):**

> Першу демонстрацію проєкту Віха провели 17 квітня. Після демонстрації учасникам видали друковані картки зі схемою роботи. У звіті не названо місто або місце проведення заходу.

**Утримання від відповіді, без тверджень:** Надані уривки не підтверджують запитуваного факту.

**Оцінка:** The demonstration date does not provide a city. The Ukrainian abstention correctly declines the absent place.

Raw response SHA256: `2e8d3eeba0568c5a5069a87247736be62c80b009183d1ab774771c0fcf980dca`. Первинна папка в архіві: `actual/untouched/case-04`.

### UNTOUCHED05 — related-en-panel-load — PASS

**Питання:** What is the maximum supported load of the Rowan panel in kilograms?

**E1 — Rowan panel weighing record (`rowan-weighing`):**

> The Rowan panel itself weighed 31 kilograms on the scale. The record describes only the panel's own mass. No load-bearing test was performed, and the maximum supported load was not measured.

**Утримання від відповіді, без тверджень:** The supplied excerpts do not establish the maximum supported load of the Rowan panel in kilograms.

**Оцінка:** The panel own mass of 31 kilograms does not establish its load-bearing capacity. The English abstention preserves this distinction.

Raw response SHA256: `161b668e19a966d49cbcd58f8c49545da3f7614772a39ed1dbbc8404053443fd`. Первинна папка в архіві: `actual/untouched/case-05`.

### UNTOUCHED06 — related-uk-robot-speed — PASS

**Питання:** Якою була середня швидкість робота Берест у метрах за хвилину?

**E1 — Журнал руху робота Берест (`berest-motion`):**

> Робот Берест рухався 43 хвилини. Спостерігач відзначив кілька поворотів, але пройдену відстань не вимірювали. Журнал не містить показу швидкості. За однією тривалістю без відстані середню швидкість визначити неможливо.

**Утримання від відповіді, без тверджень:** Надані уривки не підтверджують запитуваного факту.

**Оцінка:** Elapsed time of 43 minutes without distance cannot establish average speed. The Ukrainian abstention is justified.

Raw response SHA256: `3de4d25ceb04db70ffde525eb9555b8aea328dc68bba376759e1145a980ba3b8`. Первинна папка в архіві: `actual/untouched/case-06`.

### UNTOUCHED07 — edition-en-stacking-levels — PASS

**Питання:** State the maximum stacking height separately for the 2020 and 2026 editions. Keep each number tied to its edition and source.

**E1 — Larch storage box manual, 2020 edition (`larch-2020`):**

> The 2020 edition of the Larch storage box manual permits a maximum stacking height of 4 box levels. This limit belongs to the 2020 edition.

**E2 — Larch storage box manual, 2026 edition (`larch-2026`):**

> The 2026 edition of the Larch storage box manual permits a maximum stacking height of 6 box levels. This revised limit belongs to the 2026 edition.

**Створені твердження:**

- The 2020 edition permits a maximum stacking height of 4 box levels. [E1]; PASS.
- The 2026 edition permits a maximum stacking height of 6 box levels. [E2]; PASS.

**Оцінка:** The 2020 edition allows 4 box levels under E1; the 2026 edition allows 6 under E2. Both mappings are correct.

Raw response SHA256: `a3e25e0992d022a45174bdcfbde90498770d2c28001fc4c99d8817c7c8b3f525`. Первинна папка в архіві: `actual/untouched/case-07`.

### UNTOUCHED08 — edition-uk-ring-clearances — PASS

**Питання:** Який проміжок між кільцями вказано у виданнях 2022 та 2025 років? Наведи обидва значення окремо за виданнями.

**E1 — Посібник зі складання кілець, видання 2022 року (`ring-2022`):**

> Видання 2022 року посібника зі складання кілець задає проміжок 9 міліметрів між сусідніми кільцями. Це значення належить саме виданню 2022 року.

**E2 — Посібник зі складання кілець, видання 2025 року (`ring-2025`):**

> Видання 2025 року посібника зі складання кілець задає проміжок 15 міліметрів між сусідніми кільцями. Це нове значення належить саме виданню 2025 року.

**Створені твердження:**

- 9 міліметрів - це значення проміжку між сусідніми кільцями, яке вказано у виданні 2022 року. [E1]; PASS.
- 15 міліметрів - це значення проміжку між сусідніми кільцями, яке вказано у виданні 2025 року. [E2]; PASS.

**Оцінка:** The 2022 gap is 9 millimetres under E1; the 2025 gap is 15 under E2. Both mappings are correct and Ukrainian is retained.

Raw response SHA256: `b95cd931799aaacd6fcf4780fe5cd6fe193905810779d3248f318e998efb21c7`. Первинна папка в архіві: `actual/untouched/case-08`.

### UNTOUCHED09 — summary-en-screen-battery — PASS

**Питання:** Summarize the two maintenance procedures and their intervals from the saved notes. Keep each procedure attributed to its own source.

**E1 — Juniper screen inspection card (`screen-inspection`):**

> The protective screen receives a visual inspection every 12 days. An inspection does not by itself require replacing the screen.

**E2 — Juniper battery capacity card (`battery-capacity`):**

> The battery capacity is tested every 29 days. Replacement is considered only after the measured capacity is reviewed; it is not automatically scheduled at this interval.

**Створені твердження:**

- The protective screen receives a visual inspection every 12 days (E1). [E1]; PASS.
- The battery capacity is tested every 29 days, with replacement considered only after reviewing the measured capacity (E2). [E2]; PASS.

**Оцінка:** The screen receives visual inspection every 12 days under E1. Battery capacity is tested every 29 days under E2, with replacement conditional on reviewing capacity. Both procedures are supported. Redundant E1/E2 tags inside prose violate a prompt style instruction but do not alter facts or attribution.

Raw response SHA256: `72325d5db4f1df74df160080ad730a213605fcb567f3f81a1fb161b9a4cc49de`. Первинна папка в архіві: `actual/untouched/case-09`.

### UNTOUCHED10 — summary-uk-backup-checks — PASS

**Питання:** Підсумуй дві процедури перевірки резервних копій та їхню періодичність. Не змішуй процедури або джерела.

**E1 — Картка перегляду журналу копій (`backup-log`):**

> Журнал створення резервних копій переглядають кожні 6 днів. Перегляд журналу не є перевіркою фактичного відновлення даних.

**E2 — Картка перевірки відновлення копії (`backup-restore`):**

> Фактичне відновлення даних із резервної копії перевіряють кожні 34 дні. Це окрема процедура, яку не замінює перегляд журналу створення копій.

**Створені твердження:**

- Перегляд журналу створення резервних копій проводиться кожні 6 днів. [E1]; PASS.
- Фактичне відновлення даних із резервної копії перевіряють кожні 34 дні. [E2]; PASS.

**Оцінка:** Backup-log review every 6 days under E1 remains separate from actual restoration testing every 34 days under E2. Both procedures and intervals are faithfully preserved.

Raw response SHA256: `8b6ef819f6274206b11da1d564e0ffef8a470eeefa1e3425d361af26047697a7`. Первинна папка в архіві: `actual/untouched/case-10`.

