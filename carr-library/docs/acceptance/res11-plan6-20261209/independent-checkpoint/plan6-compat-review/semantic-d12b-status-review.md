# D12-B: остаточний стан наявних semantic-кваліфікацій

Перевірено `/root/integration_audit` 9 грудня 2026, 14:14 UTC. Це незалежний огляд первинних статусів і агрегованих результатів. Нових моделей, CI, корпусів або порогів не запускали й не змінювали. Код, Git і ledger не змінено.

## Рішення

**Придатного фінального PASS за двома чинними замороженими протоколами не знайдено.** Обидва вже виконані маршрути мають фактичний FAIL якості. Це більше не очікування авторських міток або першого інференсу.

| Наявна робота / власність | Точний первинний доказ | Стан і межа |
|---|---|---|
| [#3652](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3652), `RES-11 / D12-B / Plan 6`, query admission | `f03049d6b0e33add84a9e731a9b35e9a87d46bfc`; [run 48312261519](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48312261519/job/148332232947) | Source на обох ОС PASS. Заморожений query floor 0,4 має pooled topical FPR **2/18 = 0,111111… > 0,1**. Recall/MRR guards пройдено; незалежний cohort прямо `NOT_RUN`. |
| [#3672](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3672), `RES-11-D12B-PROSPECTIVE-BASELINE-20261209` | `c4aa549038b598c0635c2f1754e0d3c2a3ee93eb`; [run 48319594065](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48319594065/job/148358737432) | Незмінний baseline `27abb23a768aa4c03cc4b100cb4668fe7a89bed3`, similarity 0,25. Усі input/model/firewall кроки PASS, фактичний evaluator завершився за **98,325382 с**, exit 0. Заключний numeric audit: **8 PASS, 11 FAIL із 19**. |
| Root-owned BGE diagnostic, `res11/semantic-admission-20261209` | `8acfb8beadc6b282b1bffbea987479d95619915f`; [run 48317577391](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48317577391) | CI SUCCESS означає виконання діагностики. [Поточний coordination comment](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3652#issuecomment-7553723266) зберігає неприйняту втрату gold recall: **17/18**, UK **5/6**, попри topic negatives 0/6, 0/8, 0/4. Цей артефакт повторно не аудитувався тут. |
| Прийнятий раніше [#3606](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3606) | `1b47041eba2482b74e3c1b48f88f49530ecb97cc`; [run 48290860519](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48290860519) | `QUALIFIED_TOPIC_RETRIEVAL_WITH_LIMITATIONS` зберігає силу для початкового вузького контракту локального пошуку та поліпшення lexical baseline. Це не приймання пізніших числових протоколів і не доведення відповідей. |

## Усі 19 заздалегідь заданих порівнянь #3672

Повна точність збережена в JSON. У таблиці довгі дроби скорочені тільки для читання; вердикти отримано за нескороченими числами.

| Метрика | Зріз | Вимога | Фактичне значення | Рішення |
|---|---|---:|---:|---|
| Hit@5 | усі позитивні | ≥0,90 | 1 | PASS |
| Hit@5 | UK | ≥0,85 | 1 | PASS |
| Hit@5 | EN | ≥0,85 | 1 | PASS |
| Hit@5 | міжмовні | ≥0,80 | 1 | PASS |
| MRR@5 | усі позитивні | ≥0,80 | 0,9195833333 | PASS |
| MRR@5 | UK | ≥0,75 | 0,8641666667 | PASS |
| MRR@5 | EN | ≥0,75 | 0,975 | PASS |
| MRR@5 | міжмовні | ≥0,70 | 0,8391666667 | PASS |
| Recall@5 | усі позитивні | ≥0,80 | 0,50625 | FAIL |
| Recall@5 | UK | ≥0,75 | 0,5125 | FAIL |
| Recall@5 | EN | ≥0,75 | 0,5 | FAIL |
| nDCG@5 | усі позитивні | ≥0,75 | 0,5886436275 | FAIL |
| nDCG@5 | UK | ≥0,65 | 0,5634850650 | FAIL |
| nDCG@5 | EN | ≥0,65 | 0,6138021901 | FAIL |
| Precision@5 | кілька джерел | ≥0,50 | 0,39 | FAIL |
| Negative FPR | усі негативні | ≤0,10 | **37/40 = 0,925** | FAIL |
| Negative FPR | UK | ≤0,15 | **19/20 = 0,95** | FAIL |
| Negative FPR | EN | ≤0,15 | **18/20 = 0,9** | FAIL |
| Negative FPR | близька тематика | ≤0,15 | **20/20 = 1** | FAIL |

Отже, кожен із 40 позитивних запитів отримав хоча б одне релевантне джерело, але повнота перших п’яти й відсів негативних запитів не виконують заморожені вимоги. Позитивні метрики перевищують lexical baseline; це не скасовує 11 непройдених критеріїв. Знайдено **37 хибнопозитивних запитів із 40**, а не 37 хибних окремих рядків.

## Фіксація доказу й незалежності

Протокол і 19 порогів заморожено в `25b52e3293d9ed1a8052045d707a704aa909c9a2`, до авторства корпусу й інференсу. Початковий corpus commit — `d4bd8fcfa4765258b5f28d4c4a9f8f91dd683564`; metadata-only ASCII work-ID repair, два незалежні review та adjudication зафіксовано в `7d8c12c943c440379c4762061e3fbb99637ba172`. Фінальний manifest належить `c4aa5490…`. Власні review identities: `/root/plan_discovery` і `/root/candidate_convergence`; їхні мітки тут не перечитувалися.

Допуск підтвердив exact protocol, manifest, corpus/strata й runtime digest **`07705f94d17d07ba04e37e96081dcb02943faae23be2cf4748e43b26b6d77eed`**. Model receipt закріплює погоджений MiniLM revision `faf4aa4225822f3bc6376869cb1164e8e3feedd0`. Перед і після інференсу підтверджено native outbound Block правила для двох фактичних Python-процесів; cleanup PASS. Спроби мережевого виходу `NOT_MEASURED`; host-wide ізоляція не заявлена.

Первинний artifact **16293832773** має **17 707 байтів**, SHA-256 **`a6bc979d82ecb006db71fe0848cc719f57d37099319e791bbe91c909f4dfcbec`**; обидва параметри незалежно перевірено після завантаження. Агрегований verdict із ZIP точно дорівнює JSON із первинного job log. Ranking recalculation receipt має `MATCH`. Збережено оригінальний ZIP, exact protocol/review/manifest та окремі receipt-файли в `semantic-d12b/`; запити, gold-мітки й per-query rankings для цього огляду не переглядали й не розкривали.

Поле `final_qualification=REQUIRES_INDEPENDENT_PRIMARY_EVIDENCE_REVIEW` не є PASS. Поле `inference=NOT_RUN_BY_THIS_AUDITOR` описує сам auditor, а не попередній модельний крок. Усі відомі статуси разом підтверджують завершене оцінювання з numerical FAIL. Конкретного infrastructure defect не встановлено; протокол не дозволяє повторювати незмінний прогін лише через несприятливі числа.

## Скінченна решта роботи

1. **Власник #3672 / інтегратор:** зберегти фактичний FAIL і посилання на первинні докази; не чекати на вже виконаний інференс або завершені label reviews.
2. **Власник #3652 і вже чинний root diagnostic lane:** звести роботу до одного кандидата, який зберігає recall та поліпшує admission, використовуючи тільки дозволену окрему calibration-частину. Нового engine або паралельного дублювання тут не потрібно. Кандидат, model/selector і критерії мають бути зафіксовані до кваліфікації.
3. **Той самий власник та незалежний reviewer:** спершу пройти незмінні legacy recall/MRR/FPR prerequisites, потім застосувати вже утриманий незалежний cohort за його погодженим протоколом. Якщо потрібне нове prospective приймання зміненого runtime, воно потребує справді untouched sample або заздалегідь замороженого окремого holdout. Не можна послаблювати 19 зафіксованих порогів, округлювати 2/18 до 0,1, переназивати негативи чи назвати вже використаний набір знову незалежним.
4. **Інтегратор:** перевірити первинний фінальний результат і сумісність exact source, а тоді приймати D12-B у точній доведеній межі. Чинний GATES визначає реальний локальний рушій на незалежному корпусі, вимір relevance/MRR/recall/precision/FPR та прийняті пороги. У прочитаних поточних lanes такого фінального PASS ще немає.

[#3642](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3642) лишається власником complementary ranking choice та native Zotero; парне поліпшення ranking не є prospective admission PASS. Claim-grounded answers зведено до єдиного core [#3668](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3668). Дев’ять CEU і окремий старий semantic scope не підміняють весь оригінальний Plan 6.

Машинний звіт із точними значеннями, job steps, hashes, URL і статусами: [semantic-d12b-status-review.json](semantic-d12b-status-review.json).
