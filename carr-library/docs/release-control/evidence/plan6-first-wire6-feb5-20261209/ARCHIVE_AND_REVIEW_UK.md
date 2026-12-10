# Перші оригінали wire6: архів і семантична перевірка

Архів зберігає **всі десять початкових ZIP** run **48440216215**, attempt **1**,
source **feb5e6c937f8f46bda96fa20cba3630a329f49ed**. Жоден ZIP не перепаковано,
жодна відповідь, fixture, label або результат не замінені.

Сумарно це **2 860 606 байтів ZIP**, **1124 члени**, **8 095 237 нестиснених байтів**.
Оригінали лежать у `originals/`. У `custody/member-streams/` збережено точні
base64 bytes релевантних JSON/TXT; повні повторні backup/originals копії залишаються
в ZIP. Окреме дублювання кожної backup-копії у Git-файл не виконувалося.

## Первинний custody run

Read-only transport виконався як перший push run **48445229825**, attempt **1**,
source **96933dc6bbcd97b99bd5b11bd394df4e9fa2d390**. Усі десять jobs завершилися
SUCCESS. Кожен перед завантаженням виконав **47/47** native Python controls.
Це успішність збереження оригіналів; вона не замінює початковий quality FAIL.

Frozen cloud receiver має Git blob
`0bfff55209c6892a06b06162e186fd15972e4cef`,
SHA-256 `4c77626299e4fe6238fb853cf6cc4cb21ee5991a8b1ee2326a4dd06a3d04b849`.
Вісім original job logs пройшли його цілком. Первинне читання v6/v7 лишається
**REJECTED / PARTIAL_LOG_TRANSFER**; цей висновок не переписано.

## Точна причина двох framing failures

У v6 raw log додатковий U+FEFF BOM стоїть перед timestamp рядка 607
(`source-before.json`, chunk 2). У v7 це рядок 599, chunk 14.
Frozen reader прибирає BOM лише на початку файла, тому ігнорує ці два markers.
Повторне читання тих самих завершених jobs повернуло байтово тотожні logs.

Пізніша окрема перевірка встановила: обидва chunks **присутні в початкових raw
logs**, а не втрачені з оригінального ZIP. Їхні payload та всі інші 18 chunks
кожного stream збігаються з повним authenticated `source-before.json`
із початкового source artifact **16350683556**.

Цей незмінний член збережено один раз у `custody/recovered/source-before.json`:

- 223 835 байтів;
- SHA-256 `4bd6f5fb68456aed9f28e5c120a0dc8e7b39d304fa164736e10a3766bb9efb80`;
- CRC32 `573fa57e`.

Окремий `custody/cross-artifact-source-before-recovery.json` прив'язує його до
обох початкових target inventories та зіставляє всі **19/19** raw chunks.
`custody/embedded-bom-findings.json` уточнює первинний діагноз. Перші partial
intakes, обидва незмінні logs і strict REJECTED залишені поруч.

**Жоден log не виправлявся; strict receiver не послаблювався; PASS йому не
приписано.** Нового CI/model/evaluator запуску для recovery не було.
Усі **672 вибрані member identities** мають збережені початкові bytes:
670 у перших complete member streams, дві однакові source-before identities —
через окреме exact cross-artifact recovery. Всі 490 case files були повністю
authenticated ще до цього уточнення.

## Усі 70 відповідей перевірені

`review-bundles/` містить сім читабельних похідних наборів по десять cases.
У них збережені початкові питання, повні джерела, фактичні selected inputs,
request messages, raw responses, saved claims/rendering, оригінальні results
і SHA-256/CRC bindings. Самі bundles не призначають quality verdict.

Оригінальні незалежні reviews додано без зміни:

- v1–v2: 19 із 20 semantic PASS;
- v3–v5: 23 із 30 semantic PASS;
- v6–v7: 11 із 20 semantic PASS.

Підсумковий root adjudication у `semantic-review-summary.json` підтверджує
**53/70 semantic PASS, 17/70 FAIL**; первинні automatic checks мали **58/70 PASS**.
Залишено правильні initial failures і п'ять додатково знайдених семантичних
провалів серед automatic PASS. Умови policy, labels і thresholds не змінено;
прихований audit і цитований source text не рахувалися згенерованою відповіддю.
Стилістичні чи довільні вимоги до порядку речень не додавалися.

Цей архів не означає приймання Plan6, fresh qualification, production activation
або ручну перевірку NVDA/клавіатурою. Початкові невдалі результати залишаються
невдалими. Інвентар містить точний шлях, Git blob, SHA-256 і розмір кожного
доданого доказу.
