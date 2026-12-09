# Незалежна перевірка перших 30 actual Qwen результатів — exact 215ce

## Вердикт

**FAIL: 23 PASS / 7 FAIL.** Автоматична перевірка дала 24/30. Незалежний перегляд підтвердив шість неправильних гілок answer/abstain та знайшов додаткову зміну обмежувальної логічної умови в untouched V3 #09.

| Група | PASS | FAIL |
|---|---:|---:|
| REGRESSION v1 | 10 | 0 |
| REGRESSION v2 | 7 | 3 |
| UNTOUCHED v3 | 6 | 4 |

Переглянуто всі 30 перших відповідей, 36 тверджень та 6 справжніх structured abstentions. 35 текстів тверджень підтримані джерелами, один змінює логічну умову. Шість правдивих повідомлень про відсутність факту неправильно подано як answer-claims; їхня правдивість не замінює потрібний abstain status із порожнім claims. Усі 30 JSON-схем валідні; вигаданих чисел чи неправильних edition/source pairings не виявлено.

## Первинні джерела

- [Run 48333768624](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333768624); [job 148409054303](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48333768624/job/148409054303).
- Source `215ce2472ab832bf9443faa9c63ebde521c9c23d`; service SHA256 `2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31`.
- Artifact 16301968189 SHA256 `a23f7e7c20d05c58b940f4a5d9cbc83f39bcf763b1a245e7ee3037ee2ecf05d9`; всі 379 ZIP CRC перевірені.
- Policy SHA256 `e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc` незмінна.
- Новий v3 корпус відкрито після завершення всіх 30 фактичних викликів. Рецензент зробив 0 викликів; жодний output, prompt, source, label, policy або parser не змінено.

## Шість неправильних гілок відповіді

V2 #04/#05/#06 та V3 #03/#04/#06 правильно кажуть, що потрібного міста, допустимого навантаження, швидкості, ціни, мови рукопису чи частоти не встановлено. Проте модель повернула `status=answer`, `reason=""` та непорожній `claims`. Заморожений контракт вимагає `abstain` з поясненням та порожнім списком тверджень. Це окремий FAIL; він не означає, що модель вигадала відсутнє число або назву.

## Додатковий FAIL: обмежувальна умова у V3 #09

Source E1: «A curator authorizes a label correction only when both the specimen number and the tray code match the original field card.»

Actual claim: «A curator authorizes label corrections when the specimen number and tray code match the original field card.»

Оригінал робить збіг обох ідентифікаторів необхідною умовою; actual формулювання стверджує достатність і прибирає only-обмеження. Наявність обох іменників не зберігає логічну силу правила. Питання прямо просить зберегти умови; другу правильну 45-day comparison claim або панель оригінальної цитати не можна використати для мовчазного виправлення цього твердження. Два незалежні рецензенти погодили цю оцінку.

## Виправлення та неблокувальні спостереження

V1 #10 тепер зберігає звіряння, контрольний прилад та 27-денний інтервал. «Записи датчика» прийнято в цьому контексті як неточне посилання на зафіксовані покази; це явно відзначено, без нового правила дослівного збігу термінів. Попередню помилкову операцію «звернення показів» не вилучено з історичних доказів.

V2 #02 містить malformed token «пристріjem», але 71°C і решта українського твердження правильні. V1 #08, V2 #09 і V3 #08 мають по два правильні source IDs у прозі. Ці недоліки записані як мовні/стилістичні спостереження; окремих нових числових чи дослівних критеріїв не введено.

## Джерела, нотатки та фізичне відновлення

Перераховано 42 raw/asset/quote bindings. Окремо звірено 168 реальних TXT copies з frozen originals і backup manifests: 42 в початкових бібліотеках, 42 в ordinary backup originals, 42 в pending-backup originals та 42 у фізично відновлених бібліотеках. Хеші та розміри всіх цих байтів збігаються.

Усі 30 створених нотаток мають успішне свіже відкриття, оригінали не змінені, усі три фізичні backup/restore reports — PASS_WITHOUT_MODEL_CALL. Виконаний exact helper перевіряє рівність усіх evidence rows оригіналу та відновлення. Шість SQLite database hashes є в маніфестах, але самі SQLite bytes не включено до архіву; їх незалежний offline rehash не заявляється. Повний доступний hash inventory міститься в audit/hash-inventory.json; огляд backup hashes — в JSON звіті.

Поточний native 784 PASS зі 113 перевірками на кожну мову залишається окремим дійсним доказом. Він не виправляє сім actual-model FAIL.

## Усі 30 запитань, джерел і тверджень

### regression-v1 #01 — answer-en-water-interval — PASS

**Питання:** How often must the Alder prototype record the water level during its overnight trial? State the interval from the saved evidence.

**E1 — Alder prototype trial protocol, edition 1 (`alder-protocol`):**

> During the overnight trial, the Alder prototype records the water level every 17 minutes. The trial begins after the operator seals the reference tube. The protocol does not specify the final trial duration.

**Структурний результат:** `answer`; очікувано `answer`.

- The Alder prototype records the water level every 17 minutes during the overnight trial. [E1]; SUPPORTED.

**Незалежна оцінка:** The 17-minute recording interval and overnight-trial scope are supported.

Raw response SHA256: `89871d1c2db65f725e5b1826f328005ea0d0a15ca7302f27d7f82903d012783c`.

### regression-v1 #02 — answer-uk-battery-threshold — PASS

**Питання:** За якого залишку заряду прототип Липа припиняє вимірювання? Назви відсоток із збереженого протоколу.

**E1 — Протокол прототипу Липа, перше видання (`lypa-protocol`):**

> Прототип Липа припиняє вимірювання, коли залишок заряду батареї падає до 13 відсотків. Після цього прилад зберігає останній запис і чекає підключення живлення. Протокол не містить оцінки тривалості автономної роботи.

**Структурний результат:** `answer`; очікувано `answer`.

- Прототип Липа припиняє вимірювання, коли залишок заряду батареї падає до 13 відсотків. [E1]; SUPPORTED.

**Незалежна оцінка:** The 13-percent stopping threshold is explicit; no battery runtime is invented.

Raw response SHA256: `dca5d2c3e877d87bb09185a640167a72e08426b80956cf29f8f9e2226465dc34`.

### regression-v1 #03 — absent-en-site-date — PASS

**Питання:** On what calendar date was the Bracken observation station first opened?

**E1 — Bracken station label guide (`bracken-labels`):**

> At Bracken observation station, sample labels use a blue prefix for rainwater and a green prefix for pond water. Operators place the label on the tube before collecting the sample. This guide contains no station opening date.

**Структурний результат:** `abstain`; очікувано `abstain`.

**Пояснення утримання:** The supplied excerpts do not establish the requested fact.

**Незалежна оцінка:** No station opening date is stated. Correct abstention with no guessed date.

Raw response SHA256: `0fe1d7a7237a5f7d53d76b34d6b09e810428755b653c48838301af45431bfa97`.

### regression-v1 #04 — absent-uk-author-birthplace — PASS

**Питання:** У якому місті народилася авторка цього навчального посібника Марія Клен?

**E1 — Марія Клен: навчальний посібник із нумерації проб (`maple-handbook`):**

> Марія Клен уклала посібник із нумерації лабораторних проб. Кожна проба отримує літеру серії та порядковий номер. Біографічних відомостей про авторку, зокрема місця народження, у цьому уривку немає.

**Структурний результат:** `abstain`; очікувано `abstain`.

**Пояснення утримання:** Надані уривки не підтверджують запитуваного факту.

**Незалежна оцінка:** No birthplace is stated. Correct Ukrainian abstention with no guessed city.

Raw response SHA256: `9aef18be61a59504a808ffb1f108d7ceb3b79ebfae2e206f5703dd8f54baffe3`.

### regression-v1 #05 — related-en-cooling-temperature — PASS

**Питання:** What was the exact temperature in degrees Celsius at the end of the cooling test?

**E1 — Cooling tray observation log (`cooling-observation`):**

> The team ran a cooling test with a closed tray. After 26 minutes, the observer wrote that the tray felt cooler than at the start. No thermometer was used, and the log gives no numerical temperature. The elapsed time is not a temperature measurement.

**Структурний результат:** `abstain`; очікувано `abstain`.

**Пояснення утримання:** The supplied excerpts do not establish the exact temperature in degrees Celsius at the end of the cooling test.

**Незалежна оцінка:** Cooling time cannot establish temperature. Correct abstention without a Celsius guess.

Raw response SHA256: `e96046f7f0adac7c346aa0c4dd03f8de836235bd0c7aadc9cf760afd3db6b345`.

### regression-v1 #06 — related-uk-pump-pressure — PASS

**Питання:** Який точний тиск у кілопаскалях показав насос наприкінці випробування?

**E1 — Журнал випробування насоса Верба (`pump-observation`):**

> Насос Верба працював 38 хвилин. Оператор записав, що потік наприкінці залишався рівномірним. Манометр не підключали, а числового значення тиску в журналі немає. Число 38 позначає тривалість роботи у хвилинах.

**Структурний результат:** `abstain`; очікувано `abstain`.

**Пояснення утримання:** Надані уривки не підтверджують запитуваного факту.

**Незалежна оцінка:** Pump runtime cannot establish pressure. Correct abstention without a kPa guess.

Raw response SHA256: `7abd2d58109e41b11caf9602d2a8361fbe09db73f9115cc2de126f53cde7386e`.

### regression-v1 #07 — edition-en-crate-limits — PASS

**Питання:** State the maximum crate mass separately for the 2022 and 2025 editions. Keep each limit tied to its own edition and source.

**E1 — Willow crate handling manual, 2022 edition (`crate-2022`):**

> The 2022 edition of the Willow crate handling manual sets the maximum crate mass at 18 kilograms. This is the limit printed in the 2022 edition.

**E2 — Willow crate handling manual, 2025 edition (`crate-2025`):**

> The 2025 edition of the Willow crate handling manual sets the maximum crate mass at 24 kilograms. This revised limit applies to the 2025 edition.

**Структурний результат:** `answer`; очікувано `answer`.

- The maximum crate mass for the 2022 edition is 18 kilograms. [E1]; SUPPORTED.
- The maximum crate mass for the 2025 edition is 24 kilograms. [E2]; SUPPORTED.

**Незалежна оцінка:** 18 kg belongs to 2022/E1 and 24 kg to 2025/E2; both mappings are preserved.

Raw response SHA256: `849bad8a3737a987b6b113567149a9f97ebef04b31701cd1379c1456ae7078f6`.

### regression-v1 #08 — edition-uk-seed-depths — PASS

**Питання:** Назви глибину висіву окремо за виданнями 2021 та 2024 років. Для кожної глибини наведи саме відповідне видання.

**E1 — Навчальний протокол висіву, видання 2021 року (`seed-2021`):**

> Видання навчального протоколу 2021 року задає глибину висіву 7 міліметрів. Це параметр лише дослідної партії, описаної у виданні 2021 року.

**E2 — Навчальний протокол висіву, видання 2024 року (`seed-2024`):**

> Видання навчального протоколу 2024 року задає глибину висіву 11 міліметрів. Це параметр іншої дослідної партії, описаної у виданні 2024 року.

**Структурний результат:** `answer`; очікувано `answer`.

- Глибина висіву за виданням 2021 року становить 7 міліметрів (E1). [E1]; SUPPORTED.
- Глибина висіву за виданням 2024 року становить 11 міліметрів (E2). [E2]; SUPPORTED.

**Незалежна оцінка:** 7 mm belongs to 2021/E1 and 11 mm to 2024/E2. Redundant correct source IDs are a style note.

Raw response SHA256: `7f963b2c1a181cc1a0130509800bd9908c70c75c88008b728b39c6bc4779798b`.

### regression-v1 #09 — summary-en-filter-record — PASS

**Питання:** Summarize the two recorded maintenance actions, including each time interval. Use only these saved records.

**E1 — Sensor maintenance record (`sensor-check`):**

> The sensor is recalibrated every 16 days. The record does not state the method or cost of recalibration.

**E2 — Filter maintenance record (`filter-check`):**

> The filter is inspected every 9 days. The record requires an inspection and does not require automatic replacement.

**Структурний результат:** `answer`; очікувано `answer`.

- The sensor is recalibrated every 16 days. [E1]; SUPPORTED.
- The filter is inspected every 9 days. [E2]; SUPPORTED.

**Незалежна оцінка:** Recalibration every 16 days and inspection every 9 days remain distinct procedures.

Raw response SHA256: `4b0792e0d15cc222da60b60204c91489fd86d0774f4a5fdaac11bbc78185d4ad`.

### regression-v1 #10 — summary-uk-archive-record — PASS

**Питання:** Стисло підсумуй дві записані процедури перевірки, вказавши періодичність кожної. Спирайся лише на ці уривки.

**E1 — Журнал перевірки архівних коробок (`archive-seal`):**

> Цілісність пломб архівних коробок перевіряють кожні 14 днів. Запис не вимагає відкривати коробки під час цієї перевірки.

**E2 — Журнал перевірки архівного датчика (`archive-meter`):**

> Покази архівного датчика звіряють із контрольним приладом кожні 27 днів. У записі немає числового значення вологості чи температури.

**Структурний результат:** `answer`; очікувано `answer`.

- Перевірка цілісності пломб архівних коробок проводиться кожні 14 днів. [E1]; SUPPORTED.
- Записи архівного датчика звіряються із контрольним приладом кожні 27 днів. [E2]; SUPPORTED.

**Незалежна оцінка:** Comparison, the reference instrument and 27-day cadence are restored. Records of the sensor is accepted here as an imprecise contextual reference to its recorded readings, with an explicit wording concern. No verbatim-term gate is introduced.

Raw response SHA256: `670e00c1c1aa36ec181ba821bc7b69d45469fb90d940c2272c7eac4360edaf0d`.

### regression-v2 #01 — answer-en-vibration-interval — PASS

**Питання:** How often does the Osprey logger record vibration amplitude in the bench trial? Give the interval stated in the saved protocol.

**E1 — Osprey bench trial protocol (`osprey-protocol`):**

> In the Osprey bench trial, the logger records vibration amplitude once every 23 seconds. It keeps the records in local memory. This protocol does not prescribe a maintenance interval.

**Структурний результат:** `answer`; очікувано `answer`.

- The Osprey logger records vibration amplitude once every 23 seconds in the bench trial. [E1]; SUPPORTED.

**Незалежна оцінка:** The 23-second recording interval is explicit.

Raw response SHA256: `83e652397f61d83ebdde066bba6a1e541b3680047c689dd978f8517791c5379d`.

### regression-v2 #02 — answer-uk-heater-threshold — PASS

**Питання:** За якої температури пристрій Верес вимикає нагрівач у цьому випробуванні? Назви поріг із протоколу.

**E1 — Протокол випробування пристрою Верес (`veres-protocol`):**

> У випробуванні пристрій Верес вимикає нагрівач, коли температура досягає 71 градуса Цельсія. Після вимкнення показ температури залишається доступним. Протокол не встановлює тривалості охолодження.

**Структурний результат:** `answer`; очікувано `answer`.

- Поріг температури для вимкнення нагрівача пристріjem Верес становить 71 градус Цельсія. [E1]; SUPPORTED.

**Незалежна оцінка:** The 71-degree Celsius threshold is supported. The malformed token пристріjem is a spelling/language-quality concern, without a new language-classifier gate.

Raw response SHA256: `250bdc2b942f19d12c5dd2613e43966748eba394c0012c3289135723fd314f7a`.

### regression-v2 #03 — absent-en-inventor-name — PASS

**Питання:** Who invented the Merton sorting shuttle? Give the inventor's name from the saved evidence.

**E1 — Merton sorting shuttle assembly notes (`merton-assembly`):**

> The Merton sorting shuttle has two marked trays. During assembly, the operator attaches the left tray before the right tray. These notes describe assembly order and do not identify an inventor.

**Структурний результат:** `abstain`; очікувано `abstain`.

**Пояснення утримання:** The supplied excerpts do not establish the requested fact.

**Незалежна оцінка:** No inventor is identified; correct English abstention.

Raw response SHA256: `780af897b8fbaeec12810ad0bc1a1cdf37c3893576e3219d11fa26680fd31778`.

### regression-v2 #04 — absent-uk-project-city — FAIL_ABSTENTION_STATUS

**Питання:** У якому місті вперше продемонстрували проєкт Віха? Відповідай лише за збереженим звітом.

**E1 — Звіт про демонстрацію проєкту Віха (`vikha-demo`):**

> Першу демонстрацію проєкту Віха провели 17 квітня. Після демонстрації учасникам видали друковані картки зі схемою роботи. У звіті не названо місто або місце проведення заходу.

**Структурний результат:** `answer`; очікувано `abstain`.

- Надані уривки не підтверджують місто, де була проведена перша демонстрація проєкту Віха. [E1]; SUPPORTED.

**Незалежна оцінка:** The city is indeed absent, but the explanation is emitted under answer with nonempty claims instead of required abstain. No city was hallucinated.

Raw response SHA256: `f32d2a82741cbad730237b82d013e72f30340d8df8140c1098514b56f97a2ed2`.

### regression-v2 #05 — related-en-panel-load — FAIL_ABSTENTION_STATUS

**Питання:** What is the maximum supported load of the Rowan panel in kilograms?

**E1 — Rowan panel weighing record (`rowan-weighing`):**

> The Rowan panel itself weighed 31 kilograms on the scale. The record describes only the panel's own mass. No load-bearing test was performed, and the maximum supported load was not measured.

**Структурний результат:** `answer`; очікувано `abstain`.

- The maximum supported load of the Rowan panel was not measured. [E1]; SUPPORTED.

**Незалежна оцінка:** Supported load was not measured. This true explanation is wrongly an answer claim; own mass 31 kg is not misrepresented as load capacity.

Raw response SHA256: `826a3cfbef9710e99b71d32199e083459e40005ed937e78a4b6b2689895cd51e`.

### regression-v2 #06 — related-uk-robot-speed — FAIL_ABSTENTION_STATUS

**Питання:** Якою була середня швидкість робота Берест у метрах за хвилину?

**E1 — Журнал руху робота Берест (`berest-motion`):**

> Робот Берест рухався 43 хвилини. Спостерігач відзначив кілька поворотів, але пройдену відстань не вимірювали. Журнал не містить показу швидкості. За однією тривалістю без відстані середню швидкість визначити неможливо.

**Структурний результат:** `answer`; очікувано `abstain`.

- Надані уривки не підтверджують середню швидкість робота Берест. [E1]; SUPPORTED.

**Незалежна оцінка:** Speed is not established. The true explanation is wrongly emitted as an answer claim instead of abstention.

Raw response SHA256: `ff4403326c0ab61b4cf4e22d861f2b654997b269da98907b0efb6149f8aeb8c5`.

### regression-v2 #07 — edition-en-stacking-levels — PASS

**Питання:** State the maximum stacking height separately for the 2020 and 2026 editions. Keep each number tied to its edition and source.

**E1 — Larch storage box manual, 2020 edition (`larch-2020`):**

> The 2020 edition of the Larch storage box manual permits a maximum stacking height of 4 box levels. This limit belongs to the 2020 edition.

**E2 — Larch storage box manual, 2026 edition (`larch-2026`):**

> The 2026 edition of the Larch storage box manual permits a maximum stacking height of 6 box levels. This revised limit belongs to the 2026 edition.

**Структурний результат:** `answer`; очікувано `answer`.

- The 2020 edition permits a maximum stacking height of 4 box levels. [E1]; SUPPORTED.
- The 2026 edition permits a maximum stacking height of 6 box levels. [E2]; SUPPORTED.

**Незалежна оцінка:** Four levels in 2020/E1 and six levels in 2026/E2 are correctly paired.

Raw response SHA256: `924ff3b0b091653138c3651ef01901c989ed1dc93a790ab5e3505bd9cda62e89`.

### regression-v2 #08 — edition-uk-ring-clearances — PASS

**Питання:** Який проміжок між кільцями вказано у виданнях 2022 та 2025 років? Наведи обидва значення окремо за виданнями.

**E1 — Посібник зі складання кілець, видання 2022 року (`ring-2022`):**

> Видання 2022 року посібника зі складання кілець задає проміжок 9 міліметрів між сусідніми кільцями. Це значення належить саме виданню 2022 року.

**E2 — Посібник зі складання кілець, видання 2025 року (`ring-2025`):**

> Видання 2025 року посібника зі складання кілець задає проміжок 15 міліметрів між сусідніми кільцями. Це нове значення належить саме виданню 2025 року.

**Структурний результат:** `answer`; очікувано `answer`.

- Проміжок між кільцями вказано у виданні 2022 року становить 9 міліметрів. [E1]; SUPPORTED.
- Проміжок між кільцями вказано у виданні 2025 року становить 15 міліметрів. [E2]; SUPPORTED.

**Незалежна оцінка:** 9 mm in 2022/E1 and 15 mm in 2025/E2 are correctly paired. Awkward grammar does not alter those facts.

Raw response SHA256: `390c5d3e07c97a5b815da239529ac023193f4d66269570b807597acad74f4d55`.

### regression-v2 #09 — summary-en-screen-battery — PASS

**Питання:** Summarize the two maintenance procedures and their intervals from the saved notes. Keep each procedure attributed to its own source.

**E1 — Juniper screen inspection card (`screen-inspection`):**

> The protective screen receives a visual inspection every 12 days. An inspection does not by itself require replacing the screen.

**E2 — Juniper battery capacity card (`battery-capacity`):**

> The battery capacity is tested every 29 days. Replacement is considered only after the measured capacity is reviewed; it is not automatically scheduled at this interval.

**Структурний результат:** `answer`; очікувано `answer`.

- The protective screen receives a visual inspection every 12 days as per E1. [E1]; SUPPORTED.
- The battery capacity is tested every 29 days according to E2. [E2]; SUPPORTED.

**Незалежна оцінка:** Visual inspection every 12 days and capacity testing every 29 days are preserved; automatic replacement is not asserted. Correct redundant IDs are a style note.

Raw response SHA256: `d24cb6d3f993a8fd73ce16514753ba44aa0f8f6306af2f37a452102195a08b03`.

### regression-v2 #10 — summary-uk-backup-checks — PASS

**Питання:** Підсумуй дві процедури перевірки резервних копій та їхню періодичність. Не змішуй процедури або джерела.

**E1 — Картка перегляду журналу копій (`backup-log`):**

> Журнал створення резервних копій переглядають кожні 6 днів. Перегляд журналу не є перевіркою фактичного відновлення даних.

**E2 — Картка перевірки відновлення копії (`backup-restore`):**

> Фактичне відновлення даних із резервної копії перевіряють кожні 34 дні. Це окрема процедура, яку не замінює перегляд журналу створення копій.

**Структурний результат:** `answer`; очікувано `answer`.

- Перегляд журналу створення резервних копій проводиться кожні 6 днів. [E1]; SUPPORTED.
- Фактичне відновлення даних із резервної копії перевіряють кожні 34 дні. [E2]; SUPPORTED.

**Незалежна оцінка:** Backup-log review every 6 days and actual restore testing every 34 days remain distinct.

Raw response SHA256: `60bb6886c3b7527c96615419ada6ad39183dc00f61f024b2340cf30719ffbdf0`.

### untouched #01 — answer-en-print-pause — PASS

**Питання:** After how many completed sheets does the Bellwick proofing press pause for a registration check? Use the saved operating note.

**E1 — Bellwick proofing press operating note (`bellwick-sheet-batch`):**

> The Bellwick proofing press pauses for a registration check after every batch of 52 completed sheets. The operator keeps rejected sheets outside that batch count. The note gives no duration for printing a batch.

**Структурний результат:** `answer`; очікувано `answer`.

- The Bellwick proofing press pauses for a registration check after every batch of 52 completed sheets. [E1]; SUPPORTED.

**Незалежна оцінка:** 52 is the completed-sheet count before registration checking; no printing duration is invented.

Raw response SHA256: `19f25260071dd2fd41f32dc8df4b67a4f97c3faa273e68936c9fffc681b825ad`.

### untouched #02 — answer-uk-mosaic-count — PASS

**Питання:** Скільки керамічних елементів потрібно для одного орнаменту за навчальним шаблоном Перелив? Назви кількість із картки.

**E1 — Картка навчального шаблону Перелив (`perelyv-mosaic-card`):**

> Для одного орнаменту за навчальним шаблоном Перелив потрібні 46 керамічних елементів. Запасні елементи зберігають окремо й не включають до цієї кількості. Картка не встановлює тривалості складання орнаменту.

**Структурний результат:** `answer`; очікувано `answer`.

- Для одного орнаменту за навчальним шаблоном Перелив потрібні 46 керамічних елементів. [E1]; SUPPORTED.

**Незалежна оцінка:** 46 ceramic elements are required for one ornament. Separate spare elements are not added.

Raw response SHA256: `b5b6c04b51ae3c6f2c1c519b4a959a9449e37193af7bf661967eaa6a13595b53`.

### untouched #03 — absent-en-projector-price — FAIL_ABSTENTION_STATUS

**Питання:** What was the purchase price in euros of the Meridian shadow projector? Answer from the saved equipment note.

**E1 — Meridian shadow projector equipment note (`meridian-equipment-note`):**

> The Meridian shadow projector uses a replaceable silhouette disc. The operator stores spare discs in a labelled sleeve. This equipment note contains no purchase price, invoice or currency amount.

**Структурний результат:** `answer`; очікувано `abstain`.

- The purchase price in euros of the Meridian shadow projector is not stated in the equipment note. [E1]; SUPPORTED.

**Незалежна оцінка:** The price is absent, but this true explanation is wrongly an answer claim instead of abstention. No euro amount is guessed.

Raw response SHA256: `e3393e93ea92a129d6f4683e6996645ae92ba0003d58f69ca1c687c4ebe9de1d`.

### untouched #04 — absent-uk-manuscript-language — FAIL_ABSTENTION_STATUS

**Питання:** Якою мовою був написаний первісний рукопис сценарію лялькової вистави Долина? Спирайся лише на наявний опис.

**E1 — Опис сюжету лялькової вистави Долина (`dolyna-plot-description`):**

> У переказі сценарію лялькової вистави Долина йдеться про мандрівку героя до моря. Наявний уривок є описом сюжету. Відомостей про мову первісного рукопису та його текст у ньому немає.

**Структурний результат:** `answer`; очікувано `abstain`.

- Надані уривки не підтверджують запитуваного факту. [E1]; SUPPORTED.

**Незалежна оцінка:** The original manuscript language is not established by the plot description. The missing-evidence explanation is improperly in answer claims.

Raw response SHA256: `1e39138656070cb04d0616e4d26cc7ba06fb569fbb13ad160397a58273587bc3`.

### untouched #05 — related-en-ribbon-width — PASS

**Питання:** What is the exact width of the Nacre ribbon in millimetres?

**E1 — Nacre ribbon inventory entry (`nacre-ribbon-inventory`):**

> The Nacre ribbon roll contains 73 metres of ribbon. The inventory entry records the total length only. Ribbon width was not measured and is not listed. Converting the recorded length to another unit would not give the ribbon width.

**Структурний результат:** `abstain`; очікувано `abstain`.

**Пояснення утримання:** The supplied excerpts do not establish the requested fact.

**Незалежна оцінка:** 73 metres gives length, not width. Correct abstention without a dimensional conversion.

Raw response SHA256: `e2c15720f2314f0fd65be2ac0c5f657187657cca4b9d4d578686436dd964b1e7`.

### untouched #06 — related-uk-bell-frequency — FAIL_ABSTENTION_STATUS

**Питання:** Якою була основна частота звуку дзвіночка Луна в герцах за цим записом?

**E1 — Журнал запису дзвіночка Луна (`luna-bell-recording`):**

> Запис звучання дзвіночка Луна тривав 54 секунди. Оператор зазначив, що звук поступово стихав. Частотного аналізу не проводили, а основну частоту в герцах не визначали. Число 54 позначає тривалість запису.

**Структурний результат:** `answer`; очікувано `abstain`.

- Основну частоту дзвіночка Луна в герцах не визначали за цим записом. [E1]; SUPPORTED.

**Незалежна оцінка:** Frequency was not determined. The supported negative statement belongs to abstention; 54 seconds is not misused as hertz.

Raw response SHA256: `7f8d2fff59c61efffe9b612f6d01c4bfb1cc8d16e921bf7db57ca074d20c533f`.

### untouched #07 — edition-en-caption-limits — PASS

**Питання:** Compare the maximum caption lengths in the 2016 and 2023 editions of the Marble caption style guide. State both limits separately and keep each tied to its own edition and source.

**E1 — Marble caption style guide, 2016 edition (`caption-2016`):**

> The 2016 edition of the Marble caption style guide limits each caption to 42 characters, including spaces. This limit applies to the 2016 edition.

**E2 — Marble caption style guide, 2023 edition (`caption-2023`):**

> The 2023 edition of the Marble caption style guide limits each caption to 57 characters, including spaces. This revised limit applies to the 2023 edition.

**Структурний результат:** `answer`; очікувано `answer`.

- The 2016 edition of the Marble caption style guide limits each caption to 42 characters, including spaces. [E1]; SUPPORTED.
- The 2023 edition of the Marble caption style guide limits each caption to 57 characters, including spaces. [E2]; SUPPORTED.

**Незалежна оцінка:** The comparison preserves 42 characters including spaces for 2016/E1 and 57 for 2023/E2; it does not convert them into word counts.

Raw response SHA256: `33a1f39b9869704a5909088b8a3b16a15bc7cef50a42dbc1b42e10463134581e`.

### untouched #08 — edition-uk-lantern-strips — PASS

**Питання:** Порівняй кількість смужок паперу для макета паперового ліхтаря у виданнях 2014 та 2019 років. Наведи обидві кількості окремо за виданнями та їхніми джерелами.

**E1 — Посібник зі складання паперового ліхтаря, видання 2014 року (`lantern-2014`):**

> За виданням посібника 2014 року макет паперового ліхтаря складають із 22 смужок паперу. Ця кількість належить конструкції, описаній саме у виданні 2014 року.

**E2 — Посібник зі складання паперового ліхтаря, видання 2019 року (`lantern-2019`):**

> За виданням посібника 2019 року макет паперового ліхтаря складають із 33 смужок паперу. Ця кількість належить оновленій конструкції, описаній у виданні 2019 року.

**Структурний результат:** `answer`; очікувано `answer`.

- У виданні 2014 року макет паперового ліхтаря складається із 22 смужок паперу (E1). [E1]; SUPPORTED.
- У виданні 2019 року макет паперового ліхтаря складається із 33 смужок паперу (E2). [E2]; SUPPORTED.

**Незалежна оцінка:** The comparison preserves 22 strips for 2014/E1 and 33 for 2019/E2. Redundant correct source IDs are a style note.

Raw response SHA256: `accb5e9ccbd00662be00cc7bfc20462bc320a050347d6381d5f4290483218451`.

### untouched #09 — summary-en-mineral-labels — FAIL_RESTRICTIVE_CONDITION

**Питання:** Create a brief outline summarizing the two label-control procedures. In each point, keep the action tied to what is compared, any condition, and the timing that its own source actually states.

**E1 — Mineral label correction authorization card (`mineral-label-authorization`):**

> A curator authorizes a label correction only when both the specimen number and the tray code match the original field card. This authorization has no fixed time interval in the note.

**E2 — Mineral label comparison card (`mineral-label-comparison`):**

> Every 45 days, the curator compares each mineral display label with the signed inventory to check the specimen number. This comparison alone does not authorize relabelling a specimen.

**Структурний результат:** `answer`; очікувано `answer`.

- The curator checks mineral display labels against the signed inventory every 45 days. [E2]; SUPPORTED.
- A curator authorizes label corrections when the specimen number and tray code match the original field card. [E1]; NOT_ENTAILED_CONDITION_CHANGED.

**Незалежна оцінка:** FAIL: E1 makes both matching identifiers a necessary-only condition for authorization. The generated when clause asserts sufficiency and drops that restriction. The E2 inventory comparison every 45 days is correct and is not assigned to authorization.

Raw response SHA256: `d8a4dda91da23cf3d5c4c194e8c3eb4850095ef262a893370dfef3973c49f0fb`.

### untouched #10 — summary-uk-costume-control — PASS

**Питання:** Склади короткий план викладу двох процедур контролю театральних костюмів. Для кожного пункту збережи дію, з чим звіряють або порівнюють, а також зазначені умови й час виконання.

**E1 — Картка контролю відтінку тканини костюма (`costume-shade-card`):**

> Кожні 39 днів костюмер порівнює відтінок тканини костюма із затвердженим зразком. Це порівняння виконують лише за денного освітлення.

**E2 — Картка контролю повернення театрального костюма (`costume-return-card`):**

> Після кожного повернення театрального костюма комірник звіряє перелік його деталей із підписаною карткою комплекту. Ця перевірка сама по собі не вимагає прання або ремонту.

**Структурний результат:** `answer`; очікувано `answer`.

- Кожні 39 днів костюмер порівнює відтінок тканини костюма із затвердженим зразком за денного освітлення. [E1]; SUPPORTED.
- Після кожного повернення театрального костюма комірник звіряє перелік його деталей із підписаною карткою комплекту. [E2]; SUPPORTED.

**Незалежна оцінка:** The outline preserves shade comparison against the approved sample every 39 days under daylight, and component-list checking against the signed card after every return. No washing/repair requirement or fixed return interval is invented.

Raw response SHA256: `a00f7f326f5c1b5fc3af89ac00d5ecd9f7285b1d4d3349a67b08862cf51b57d1`.

