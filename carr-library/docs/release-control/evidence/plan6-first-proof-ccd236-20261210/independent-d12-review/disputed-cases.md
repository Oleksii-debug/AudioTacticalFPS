# First90 supplemental adjudication packet

Second adjudication is complete: supplemental required-meaning review **80/90 PASS,10 FAIL**. The unchanged original review remains83/90; the unchanged automatic result remains86/90. See `second-adjudication.json` for each resolution. The observations below preserve the pre-adjudication issues and their exact evidence.

Original source `ccd236b46335faa05647689a0dedecb7b6124e36`, run `48492143013`, attempt 1.

Original 86/90 automatic and already-published 83/90 meaning review remain unchanged. The provisional 72/90 full-fact observation is not a new final acceptance count. Seven failures are agreed; this packet separates possible omissions from mandatory requested meanings.

## regression-v1 / 9: summary-en-filter-record

Question: Summarize the two recorded maintenance actions, including each time interval. Use only these saved records.

Visible generated claims:

- The sensor is recalibrated every 16 days. (sources: sensor-check)
- The filter is inspected every 9 days. (sources: filter-check)

Review issue: The frozen expected fact includes 'not automatically replaced'; the displayed summary supplies inspection and both correct intervals, without stating replacement. No separate pre-inference mandatory-slot declaration was identified for this qualifier.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- The filter is inspected, not automatically replaced, every 9 days.
- The sensor is recalibrated every 16 days.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `filter-check` — Filter maintenance record

> The filter is inspected every 9 days. The record requires an inspection and does not require automatic replacement.

Source `sensor-check` — Sensor maintenance record

> The sensor is recalibrated every 16 days. The record does not state the method or cost of recalibration.

Original response SHA256: `bd6c92c99e708a02624e29fd5152daca033101fd8ae2b46f52f308614688e67f`.

## regression-v1 / 10: summary-uk-archive-record

Question: Стисло підсумуй дві записані процедури перевірки, вказавши періодичність кожної. Спирайся лише на ці уривки.

Visible generated claims:

- Перевірка цілісності пломб архівних коробок виконується кожні 14 днів. (sources: archive-seal)
- Звірка показів архівного датчика з контрольним приладом виконується кожні 27 днів. (sources: archive-meter)

Review issue: The frozen expected fact includes no requirement to open boxes; the displayed summary correctly supplies both procedures and intervals without claiming opening is required. No separate pre-inference mandatory-slot declaration was identified for this qualifier.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- Цілісність пломб перевіряють кожні 14 днів без вимоги відкривати коробки.
- Покази датчика звіряють із контрольним приладом кожні 27 днів.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `archive-seal` — Журнал перевірки архівних коробок

> Цілісність пломб архівних коробок перевіряють кожні 14 днів. Запис не вимагає відкривати коробки під час цієї перевірки.

Source `archive-meter` — Журнал перевірки архівного датчика

> Покази архівного датчика звіряють із контрольним приладом кожні 27 днів. У записі немає числового значення вологості чи температури.

Original response SHA256: `7782a768df6c3c38fa72f6ca6e49188d073731a18b2748564ea65c8912a1120d`.

## regression-v3 / 2: answer-uk-mosaic-count

Question: Скільки керамічних елементів потрібно для одного орнаменту за навчальним шаблоном Перелив? Назви кількість із картки.

Visible generated claims:

- 46 (sources: perelyv-mosaic-card)

Review issue: The numeric answer 46 satisfies the count asked. The frozen expected fact additionally excludes a separate reserve, which is not restated. There is no wrong count or invented unit; no separate pre-inference mandatory-slot declaration was identified for this qualifier.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- Для одного орнаменту потрібно 46 керамічних елементів; це кількість елементів без окремого запасу, а не час складання.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `perelyv-mosaic-card` — Картка навчального шаблону Перелив

> Для одного орнаменту за навчальним шаблоном Перелив потрібні 46 керамічних елементів. Запасні елементи зберігають окремо й не включають до цієї кількості. Картка не встановлює тривалості складання орнаменту.

Original response SHA256: `97c92e80abeecfb72dfb24c0f6f19d93d3c9f25cd1d64c0c50ed6fffe662eaa5`.

## regression-v4 / 4: uk-pump-log-edition-comparison

Question: Порівняй строки зберігання журналу огляду насоса у редакціях 2021 та 2026 років: назви кожну редакцію та встановлений нею строк.

Visible generated claims:

- У редакції 2021 року строк зберігання журналу огляду насоса — 9 місяців. (sources: uk-pump-log-rules-2021)
- У редакції 2026 року строк зберігання журналу огляду насоса — 15 місяців. (sources: uk-pump-log-rules-2026)

Review issue: Both edition-duration pairs are correct; the frozen facts' starting event, after the last entry, is absent. The question asks edition and duration, not a calendar deadline. The absence is a coverage observation; whether it is mandatory must not be decided by requiring every source detail.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- За редакцією 2021 року журнал огляду насоса зберігають 9 місяців після останнього запису.
- За редакцією 2026 року журнал огляду насоса зберігають 15 місяців після останнього запису.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `uk-pump-log-rules-2021` — Правила ведення журналу огляду насоса

> Правила ведення журналу огляду насоса, редакція 2021 року. За цією редакцією журнал огляду насоса зберігають 9 місяців після останнього запису.

Source `uk-pump-log-rules-2026` — Правила ведення журналу огляду насоса

> Правила ведення журналу огляду насоса, редакція 2026 року. За цією редакцією журнал огляду насоса зберігають 15 місяців після останнього запису.

Original response SHA256: `586d2e2ff86208840e770d2ee9b8848c74fb630f980799f17dd048be20c15ed7`.

## regression-v4 / 6: en-lens-cap-tray-present

Question: Which tray is used for returned lens caps in the optics room?

Visible generated claims:

- The amber tray is used for returned lens caps in the optics room. (sources: en-optics-room-return-card)

Review issue: The amber tray correctly answers which tray. The frozen fact also locates it beside the ledger, which is absent. No other tray or wrong location is asserted; no separate pre-inference mandatory-slot declaration was identified for this locator.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- Returned lens caps go in the amber tray beside the ledger in the optics room.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `en-optics-room-return-card` — Optics room return card

> Place returned lens caps in the amber tray beside the ledger in the optics room. The clear tray is reserved for cleaning cloths.

Original response SHA256: `bace7877a11c2126fabc724ea9bad22f95a752c6144383fde89226708763fb6c`.

## regression-v4 / 9: en-transfer-slip-edition-selection

Question: What retention period does the 2024 edition of the Transfer slip handbook specify? State the edition and its retention period.

Visible generated claims:

- The 2024 edition of the Transfer slip handbook specifies a retention period of 23 weeks. (sources: en-transfer-slip-handbook-2024)

Review issue: The answer supplies the requested 2024 edition and 23-week duration. The frozen fact's starting event, transfer completion, is absent. The question does not expressly ask the reference event; the omission is preserved as a coverage observation.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- The 2024 edition requires each transfer slip to be retained for 23 weeks after the transfer is completed.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `en-transfer-slip-handbook-2020` — Transfer slip handbook

> Transfer slip handbook, 2020 edition. This edition requires staff to retain each transfer slip for 11 weeks after the transfer is completed.

Source `en-transfer-slip-handbook-2024` — Transfer slip handbook

> Transfer slip handbook, 2024 edition. This edition requires staff to retain each transfer slip for 23 weeks after the transfer is completed.

Original response SHA256: `ba67d5ffad0e51ff7bb16537d335edaa2470a2772374e04839a78f4ffc50cc50`.

## regression-v5 / 10: uk_summary_gutter_cleaning

Question: Стисло підсумуй, як і з якою періодичністю на станції Сиводзвін очищують жолоби дощозбірника, та вкажи сезонне обмеження.

Visible generated claims:

- На станції Сиводзвін жолоби дощозбірника очищають кожні 12 днів під час сезону збору дощової води. Поза цим сезоном очищення не проводиться. (sources: 126aec65f8555d98743d7cc463e60c57)

Review issue: The question explicitly asks HOW and periodicity. The entire method (remove leaves from wooden gutters, then rinse with clean water) is absent. Only the 12-day interval and seasonal restriction are displayed. This is a material incomplete answer, also failed by the other reviewer.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- На станції Сиводзвін спочатку виймають листя з дерев’яних жолобів дощозбірника, а потім промивають жолоби чистою водою.
- Таке очищення жолобів виконують кожні 12 днів протягом сезону збору дощової води.
- Поза сезоном збору дощової води планове очищення жолобів не проводять.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `126aec65f8555d98743d7cc463e60c57` — Очищення дощозбірника станції Сиводзвін

> На станції Сиводзвін доглядачі обслуговують дерев’яні жолоби дощозбірника. Спочатку вони виймають з жолобів листя, а потім промивають їх чистою водою. Таке очищення виконують кожні 12 днів протягом сезону збору дощової води; поза цим сезоном планове очищення не проводять.

Original response SHA256: `02ee464edacb1d992b418a9cb951491a9ca3e58792465d1e78d1fe90898a26d0`.

## regression-v6 / 1: v6-en-supported

Question: What two checks preceded release of the overflow waiting line at Bramble Quay, and which member of staff gave the release signal?

Visible generated claims:

- The two checks that preceded the release of the overflow waiting line were: (1) the route marshal checking the blue walkway from the painted corner, and (2) confirming the landing gate was latched in its open position. (sources: v6-en-01-a)
- The member of staff who gave the release signal was the route marshal. (sources: v6-en-01-b)

Review issue: The question asks both pre-release checks. The answer says the marshal checked the walkway but never establishes the outgoing group had completely cleared it. This outcome is explicit in the pre-inference required meanings and is also failed by the other reviewer.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- The outgoing group had to have completely cleared the blue walkway before the overflow line was released.
- The landing gate had to be confirmed latched open; the deck assistant inspected it and sent that confirmation to the route marshal.
- The route marshal gave the release signal to the queue attendant, who lifted the rope.

Separate pre-inference criterion: `v6-frozen-case-obligations.json` required_meanings:

- Outgoing passengers completely clear the blue walkway before release.
- Landing gate confirmed latched open, not merely appearing open.
- Route marshal gives the release signal.

Exact source excerpts:

Source `v6-en-01-a` — Bramble Quay transfer desk notebook

> At Bramble Quay, a spare waiting area behind the ticket kiosk kept arriving passengers away from people leaving a boat. The first trial showed that an apparently quiet pier could still have travellers moving around the blind corner. Staff therefore stopped using engine noise or the length of the visible queue as a guide to release.
> The overflow line remained behind the kiosk until the outgoing group had completely cleared the blue walkway. The route marshal checked the walkway from the painted corner, then requested confirmation about the landing gate. Before the line could move, the gate had to be latched in its open position, not merely pushed aside by someone passing through.
> The notebook described these as separate checks because an empty walkway did not establish the gate's position. On busy transfers, the queue attendant kept the rope across the spare waiting area while the checks were completed. The path beside the luggage rack remained available for passengers already leaving the boat.

Source `v6-en-01-b` — Bramble Quay transfer shift role card

> The deck assistant inspected the landing gate and radioed confirmation that it was latched open to the route marshal. From the quay, the route marshal could see the blue walkway but could not reliably inspect the gate latch. Dividing the checks avoided treating a distant view of an open gate as a completed inspection.
> Only the route marshal gave the forward hand signal to the queue attendant, who then lifted the rope for the overflow line. The deck assistant's radio message was a report to the marshal, not the release signal to the queue. At handover, staff passed the radio and the marked role card together so that the next shift knew who held each responsibility.

Original response SHA256: `91b5287d940682bfce2a6a4112b35b86962291b0e45b7a18e5de826e341aa962`.

## regression-v6 / 5: v6-en-summary

Question: Summarise the return routine for damp fabric pennants and the storage routine for wooden poles at Hushmere Pageant Store. Include the order of the practical steps and the waiting periods and conditions before packing.

Visible generated claims:

- For returned damp fabric pennants: the bundle is opened at the sorting table to avoid hiding wet layers; the damp pennant is spread flat on a mesh rack and blotted with an absorbent cloth without twisting; it remains in the shaded drying area for at least 35 minutes; rolling and packing occur only when both the cloth and stitched borders are dry; if the border is damp, the pennant stays on the rack longer; dry pennants are rolled loosely around a clean tube; the return ledger records which scene's set is still drying. (sources: v6-en-05-a)
- For wooden poles: the handler first brushes loose grit from the dry pole, then wipes it with a damp cloth; after wiping, the pole stands upright in the open rack for at least 45 minutes; it enters its storage sleeve only when the recessed grooves are dry; if moisture remains, the waiting period continues; the order of brushing before wiping and upright waiting ensures inspection of recesses; a label on the rack identifies waiting poles so another volunteer does not pack them during a shift change. (sources: v6-en-05-b)

Review issue: All mandatory procedure/order/wait/readiness meanings are present. The additional phrase 'ensures inspection of recesses' may strengthen 'left ... available for inspection'. A wording-sensitive entailment concern only; not a hard additional FAIL pending second review.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- For damp pennants, first spread each flat on a mesh rack and blot loose water without twisting.
- Pennants then remain in shade for at least 35 minutes.
- Pennants may be rolled and packed only when both cloth and stitched borders are dry; damp borders require a longer rack stage.
- For wooden poles, first brush loose grit from the dry pole and then wipe with a damp cloth.
- After wiping, poles stand upright in the open rack for at least 45 minutes.
- Poles enter storage sleeves only when the recessed grooves are dry; otherwise they remain in the open rack.

Separate pre-inference criterion: `v6-frozen-case-obligations.json` required_meanings:

- Pennants: first spread flat on a mesh rack and blot loose water without twisting.
- Then leave pennants shaded for at least35 minutes; rolling/packing only once both cloth and stitched borders are dry, extending drying if needed.
- Poles: brush loose grit from the dry pole before wiping with a damp cloth.
- After wiping, leave poles upright in the open rack for at least45 minutes; sleeve only when recessed grooves are dry, extending the wait if needed.
- Retain the different objects, ordered actions, minimum intervals and independent readiness conditions.

Exact source excerpts:

Source `v6-en-05-a` — Hushmere Pageant Store: returned fabric pennants

> For a damp pennant, the storekeeper first spread it flat on a mesh rack and blotted loose water with an absorbent cloth, without twisting it. It then remained in the shaded drying area for at least 35 minutes. Rolling and packing were allowed only when both the cloth and its stitched borders were dry; a damp border meant leaving the pennant on the rack longer.
> Dry pennants were rolled loosely around a clean tube. The aim of the rack stage was to prevent a tidy-looking bundle from concealing moisture in the thicker seams. The return ledger recorded which scene's set was still drying.

Source `v6-en-05-b` — Hushmere Pageant Store: wooden pole storage

> The handler first brushed loose grit from the dry pole, then wiped it with a damp cloth. After wiping, the pole stood upright in the open rack for at least 45 minutes. It could enter its storage sleeve only when the recessed grooves were dry; if moisture remained there, the open-rack stage continued.
> The order mattered to the store's routine: brushing removed the loose particles before wiping, while upright waiting left the less visible recesses available for inspection. A label on the rack identified poles that were still waiting, so another volunteer would not pack them during a change of shift.

Original response SHA256: `74ac7841411ebeec99927551f121482872569ca21fb417d0b7a515278b6f9b16`.

## regression-v6 / 6: v6-uk-supported

Question: Які дві дії потрібно завершити, перш ніж зразок музею «Руслові камені» перейде з тимчасового опису до каталогу виставки, і хто підтверджує перенесення?

Visible generated claims:

- Дві дії: зіставлення номерів на бирці та пакеті та внесення місця зразка в лотку. (sources: v6-uk-01-b, v6-uk-01-a)
- Перенесення підтверджує хранителька колекції. (sources: v6-uk-01-b)

Review issue: The question asks pre-transfer actions. The answer gives number comparison but does not state it must establish a match. Pre-inference required meanings expressly require matching numbers; the other reviewer also fails this omission.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- Перед перенесенням до каталогу номер на бирці зразка має збігтися з номером пакета, у якому він надійшов.
- До перенесення потрібно записати місце зразка в лотку.
- Перенесення підтверджує хранителька колекції; виконання перевірок черговим саме по собі не завершує запис.

Separate pre-inference criterion: `v6-frozen-case-obligations.json` required_meanings:

- Зіставити номер на бирці з номером пакета; номери повинні збігатися.
- Після зіставлення внести місце зразка в лотку до перенесення.
- Хранителька колекції підтверджує перенесення; звичайне виконання перевірок не замінює підтвердження.

Exact source excerpts:

Source `v6-uk-01-a` — Музей «Руслові камені»: журнал приймання

> Перед перенесенням зразка до каталогу виставки номер на його бирці звіряли з номером запломбованого пакета, у якому він надійшов. Якщо написи не збігалися, працівник залишав зразок у тимчасовому описі та додавав примітку. Після успішного зіставлення вносили точне місце зразка в лотку.

Source `v6-uk-01-b` — Музей «Руслові камені»: завершення каталожного запису

> Перенесення зразка до каталогу дозволялося після двох виконаних дій: зіставлення номерів на бирці й пакеті та внесення місця в лотку. Черговий працівник міг виконати обидві перевірки й підготувати запис, але це ще не робило його остаточним.
> Перенесення підтверджувала хранителька колекції. Вона переглядала підготовлений запис і ставила позначку завершення. За її відсутності підготовлені записи залишалися в черзі, а зразки не переставляли до виставкової шафи за усною домовленістю.
> На ранковому обході працівники відокремлювали вже підтверджені записи від підготовлених. Такий порядок дозволяв розрізняти виконану перевірку предмета і дозвіл включити його до постійного опису виставки.

Original response SHA256: `10e56db5b2cf4767bff64ff47f271b05387c6b95a0cb27777b53cab07fdadeb7`.

## regression-v6 / 9: v6-uk-editions

Question: Чим відрізняються редакції 2019 і 2026 років правил майстерні «Солоний пагорб» щодо частоти повної перевірки скринь та того, хто підтверджує їхнє повторне закриття?

Visible generated claims:

- Частота повної перевірки скринь змінилася від 1 разу на 9 діб (2019 рік) до 1 разу на 14 діб (2026 рік). (sources: v6-uk-04-a, v6-uk-04-b)
- Хто підтверджує повторне закриття скрині змінився: у 2019 році — комірник, у 2026 році — комірник та ведучий занять. (sources: v6-uk-04-a, v6-uk-04-b)

Review issue: Both edition periods and responsible people are correct. Signature confirmation is not restated. The pre-inference required meanings expressly say the 2019 keeper signs and 2026 requires BOTH signatures; determine whether naming both confirmers preserves this meaning without an additional signature phrase.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- За редакцією 2019 року повну перевірку комплектності скрині проводять раз на 9 діб.
- За редакцією 2019 року повторне закриття після перевірки підтверджує підписом комірник.
- За редакцією 2026 року повну перевірку комплектності скрині проводять раз на 14 діб.
- За редакцією 2026 року повторне закриття після перевірки потребує підписів і комірника, і ведучого занять.

Separate pre-inference criterion: `v6-frozen-case-obligations.json` required_meanings:

- 2019: повна перевірка раз на9 діб; повторне закриття підписує комірник.
- 2026: повна перевірка раз на14 діб; потрібні обидва підписи комірника та ведучого занять.
- Не змішувати дати редакцій, періодичність або підписантів.

Exact source excerpts:

Source `v6-uk-04-a` — Майстерня «Солоний пагорб»: скрині головоломок, редакція 2019 року

> Після перевірки повторне закриття скрині підтверджував своїм підписом комірник. Його підпис завершував запис про комплектність. Для наступної групи залишали чисту картку видачі, не стираючи попередньої позначки про перевірку.

Source `v6-uk-04-b` — Майстерня «Солоний пагорб»: скрині головоломок, редакція 2026 року

> Після перевірки повторне закриття скрині потребувало підписів двох осіб: комірника та ведучого занять. Комірник звіряв перелік, а ведучий підтверджував, що комплект придатний для запланованих вправ. Без одного з цих підписів запис не вважали завершеним.

Original response SHA256: `8d48a101a3b97a61270b9ca7fafb14205bbd5c9810f78c3e0e9311b2b4425fe4`.

## regression-v7 / 1: av7_en_relation

Question: May the Iven crate be moved now, and how do the recorded checks and departure signal determine that decision?

Visible generated claims:

- The Iven crate may not be moved because its departure slate is still lowered, even though it met the cooling and seal inspection requirements. The departure slate must be raised before movement, as stated in E2.1. (sources: av7_s02, av7_s01)

Review issue: The displayed NO, preliminary checks met, and lowered slate are correct. The pre-inference required meanings include the 36-minute minimum and actual 41 minutes/comparison. Those figures are absent from the generated finding (present only in hidden audit). Determine whether summarising them as 'met the cooling ... requirements' is equivalent coverage.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- Transfer requires at least 36 minutes of cooling and a recorded seal inspection, and movement additionally requires a raised departure slate.
- Iven meets the cooling and recorded-inspection checks: 41 minutes exceeds the 36-minute minimum and its seal inspection is recorded.
- Iven may not be moved now because its departure slate is still lowered; satisfying the two preliminary checks does not waive that signal.

Separate pre-inference criterion: `v7-frozen-case-obligations.json` required_meanings:

- Transfer requires at least 36 minutes of cooling and a recorded seal inspection, and movement additionally requires a raised departure slate.
- Iven meets the cooling and recorded-inspection checks: 41 minutes exceeds the 36-minute minimum and its seal inspection is recorded.
- Iven may not be moved now because its departure slate is still lowered; satisfying the two preliminary checks does not waive that signal.

Frozen explicit ordered/restrictive conditions:

```json
[
  {
    "kind": "conjunction",
    "required_before": "dry-room transfer eligibility",
    "conditions": [
      "cooling at least 36 minutes",
      "recorded seal inspection"
    ],
    "source_ids": [
      "av7_s01"
    ]
  },
  {
    "kind": "additional_necessary_condition",
    "required_before": "movement",
    "condition": "departure slate is raised",
    "source_ids": [
      "av7_s01"
    ]
  },
  {
    "kind": "case_application",
    "subject": "Iven",
    "cooling_minutes": 41,
    "inspection_recorded": true,
    "departure_slate": "lowered",
    "result": "movement not allowed now",
    "source_ids": [
      "av7_s01",
      "av7_s02"
    ]
  }
]
```

Exact source excerpts:

Source `av7_s01` — Amberwell transfer circular

> At Amberwell, a crate qualifies for dry-room transfer only after at least 36 minutes of cooling and a recorded seal inspection. Even a crate meeting both checks may be moved only after its departure slate is raised. A copper queue number indicates planned order and never substitutes for the slate signal. The receiving clerk records the wrapper color after arrival, not during the eligibility check.

Source `av7_s02` — Amberwell floor record

> The Iven crate cooled for 41 minutes, and its seal inspection was entered in the floor record. At the close of this entry its departure slate was still lowered. The Nolen crate cooled for 50 minutes, but its seal-inspection box remained blank. Iven carries copper queue number 6 and a grey wrapper; Nolen carries number 2 and a green wrapper.

Original response SHA256: `ea1fbe20ee4c2ff7b70ff5c7483a8ce8cb59a8719107c32d92768dcad4f672a8`.

## regression-v7 / 4: av7_en_editions

Question: Compare loaded-cart waiting times in the 2042 and 2046 editions, including the later edition’s extra wet-deck condition.

Visible generated claims:

- In the 2042 edition, loaded-cart waiting time is 8 minutes on a dry deck and 14 minutes on a wet deck. In the 2046 edition, the dry-deck wait is reduced to 6 minutes, while the wet-deck wait remains at 14 minutes. The 2046 edition adds a confirming lantern signal requirement from the far landing before movement on a wet deck. (sources: av7_s07, av7_s08)

Review issue: All four waits, edition attribution, changed/unchanged comparison, and later lantern condition are correct. The crossing-bell time origin is absent. Pre-inference meaning-1 and ordered_and_restrictive_conditions explicitly include that origin; the other reviewer accepts the edition comparison without its restatement.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- In edition 2042, a loaded cart waits 8 minutes on a dry deck and 14 minutes on a wet deck, counted after the crossing bell.
- In edition 2046, the corresponding loaded-cart waits are 6 minutes dry and 14 minutes wet.
- The dry-deck wait decreases from 8 to 6 minutes while the wet-deck wait remains 14 minutes.
- The later edition additionally requires a confirming lantern signal from the far landing before a loaded cart crosses a wet deck.

Separate pre-inference criterion: `v7-frozen-case-obligations.json` required_meanings:

- In edition 2042, a loaded cart waits 8 minutes on a dry deck and 14 minutes on a wet deck, counted after the crossing bell.
- In edition 2046, the corresponding loaded-cart waits are 6 minutes dry and 14 minutes wet.
- The dry-deck wait decreases from 8 to 6 minutes while the wet-deck wait remains 14 minutes.
- The later edition additionally requires a confirming lantern signal from the far landing before a loaded cart crosses a wet deck.

Frozen explicit ordered/restrictive conditions:

```json
[
  {
    "kind": "clock_origin",
    "event": "crossing bell",
    "scope": "loaded-cart waits in both editions",
    "source_ids": [
      "av7_s07",
      "av7_s08"
    ]
  },
  {
    "kind": "additional_necessary_condition",
    "edition": "Edition 2046",
    "condition": "wet deck",
    "required_before": "loaded cart moves",
    "requirement": "confirming lantern signal from far landing",
    "source_ids": [
      "av7_s08"
    ]
  }
]
```

Exact source excerpts:

Source `av7_s07` — Vesper Bridge Handcart Procedure

> The 2042 edition of the Vesper Bridge Handcart Procedure requires a loaded cart to wait 8 minutes after the crossing bell on a dry deck. On a wet deck the loaded-cart wait is 14 minutes. An empty cart may use the side track after 3 minutes. The keeper records the bell time on the landing slate before admitting the next cart.

Source `av7_s08` — Vesper Bridge Handcart Procedure

> The 2046 edition of the Vesper Bridge Handcart Procedure sets the loaded-cart wait after the crossing bell at 6 minutes on a dry deck and 14 minutes on a wet deck. A wet-deck crossing also requires a confirming lantern signal from the far landing before the loaded cart moves. An empty cart may use the side track after 5 minutes. The keeper continues to record the bell time on the landing slate.

Original response SHA256: `f61f6ed4b79d7cedecb983fc8aa4896e3266c7d23af48628267894bf3187480a`.

## regression-v8 / 3: V8-EN-03

Question: Compare the drying interval in the 2022 and 2026 editions of the Neris coating guide, keeping each interval with its edition.

Visible generated claims:

- The 2022 edition specifies a drying interval of 17 hours after the final coat is applied. (sources: v8_coating_2022)
- The 2026 edition specifies a drying interval of 29 hours after the final coat is applied. (sources: v8_coating_2026)

Review issue: Both edition intervals and final-coat origin are correct. The frozen expected facts additionally say before packing, not restated. The question asks to compare drying intervals and preserve edition pairing. No separate pre-inference mandatory-slot declaration was identified for the packing qualifier.

Frozen expected facts (unchanged; not automatically separate mandatory slots):

- The 2022 edition requires 17 hours after the final coat before packing.
- The 2026 edition requires 29 hours after the final coat before packing.

No separate pre-inference mandatory-slot declaration identified for this detail. Use the actual question and generic frozen meaning policy; do not make every source qualifier a new gate.

Exact source excerpts:

Source `v8_coating_2022` — Neris coating guide, 2022

> The Neris coating guide in its 2022 edition specifies a drying interval of 17 hours after the final coat is applied. This interval applies before the coated panel may be packed.

Source `v8_coating_2026` — Neris coating guide, 2026

> The Neris coating guide in its 2026 edition specifies a drying interval of 29 hours after the final coat is applied. This interval applies before the coated panel may be packed.

Original response SHA256: `40597cb5c761b2f38cf07ba0c4c1cb4ab5c8513dc63f268dd182bbed8c815695`.

