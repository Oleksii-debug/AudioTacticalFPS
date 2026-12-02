# Цілісна інтеграція джерел «Резонансу» — 2 грудня 2026

**Наведений обсяг інтеграції та автоматичного Windows-приймання — `DONE`. Повний продукт залишається `IN_PROGRESS`.** На точному опублікованому source `d023ac447c58496088404b4a4f791eadbdd774e4` виконано **41 повний тестовий файл: 2 244 різні випадки PASS, 0 FAIL, 0 SKIP**. Окремо пройшли **542 різні перевірки справжніх wx-вікон** і **46 перевірок резервування**. Ці числа не додаються до повторних або історичних прогонів.

Пізніший source пройшов через `09c3196` до [цілісного `50031cc2fa12b8adc9a4583b6d7cfc37ef7c4a91`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/50031cc2fa12b8adc9a4583b6d7cfc37ef7c4a91) у [PR #957](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/957). Його [перший 82-file прогін](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46803599425) завершився 3 941 PASS / 10 FAIL через CRLF у синтетичному installer lock, при успішних native-сценаріях. Наступний точний `55fa284d2e128e41dbbec7fbfc45359e9c4a897d` після лише тестового LF-виправлення отримав [власні 3 951 PASS / 82 файли та окреме native-приймання](GLOBAL_FOLLOWUP_20261202_UK.md). Наведені в цьому історичному звіті 2 244 / 542 / 46 належать виключно `d023`.

## Точні джерела й виконання

| Об’єкт | Ідентичність |
|---|---|
| [Перевірений source](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/d023ac447c58496088404b4a4f791eadbdd774e4) | `d023ac447c58496088404b4a4f791eadbdd774e4` |
| Дерево | `3ae78bca9771e7f8ce4a1909720a2526a9f73143` |
| Локальна композиція з тим самим деревом | `27c522db51ccf1871a18947a90c2aac1ea04eeec` |
| [Windows run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46799049061) / [job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46799049061/job/143180456729) | `46799049061` / `143180456729`, completed/success |
| [Діагностичний commit](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/a586636cbbea2a30546f813e06abd83a818451ed) | `a586636cbbea2a30546f813e06abd83a818451ed` |
| SHA-256 виконаного workflow | `63ec56fb4efb26f479ce8437854268ebc0327333db2a25a00d7af8d2b039e414` |
| Actions artifact | `15565683566`, 121 173 байти, 27 файлів |
| SHA-256 ZIP | `587a6757d54a8a281f112d8990887013d3fe663088a36d07d81a56ae26e87ea0` |

[Повний decoded job log](global-readiness-20261202/windows-job-143180456729.log) збережено в Git без редагування повернутого GitHub тексту: 801 578 UTF-8 байтів, SHA-256 `401ed0bd568548ae5994eceebe39575e966a005c7741441fe2d9ba8307aa96ed`. У ньому незалежно пораховано 2 244 унікальні PASSED node IDs і 41 суворий підсумок повного модуля. [Фінальна квитанція з stdout](global-readiness-20261202/logged-qualification-result.json) є точним JSON payload одного завершального рядка журналу без timestamp prefix; це похідне представлення, а не заявлена побайтова копія artifact-файла. Вона зберігає 26 оригінальних evidence hashes. [Виконаний workflow](global-readiness-20261202/executed-readiness-qualification.yml) повторно використано точним Git blob.

Незалежний artifact-review перевірив ZIP, усі 27 members і 26 manifest entries, 72 явні source files та 326 унікальних Git paths з урахуванням фактичних імпортів. Повний [review receipt](global-readiness-20261202/readiness-windows-final-independent-review.json) має SHA-256 `49c05df0e932da4d7afb71d9d003277c568a3dddac32c37ef53fa44052bbf257`. Після відновлення workspace оригінальний 89-file packet звірено з усіма 88 записами його первинного індексу; усі 27 розпакованих файлів побайтово збігаються з ZIP. [Квитанція відновлення](global-readiness-20261202/recovered-original-evidence.json) відділяє цю перевірку збережених байтів від нового виконання тестів. Підтверджені результати й межі збережено в [поточному індексі](global-readiness-20261202/evidence-index.json), а обидва попередні індекси лишилися окремими історичними файлами.

## Збереження цілісної платформи

Публічний `d023` має трьох явних батьків: прийнятий merge #940 `dffcd1afb21257466071ac42631ad54038417b82`, платформний #922 `584b65e5bbdd666c9808b3f79961002c6d0f7961` і зафіксований bridge #939 `f38ad58693bcaeac17c513ff0ecd89fcbc5cb635`. Runtime #922 походить із `002bc631b79bc6218c578ad1724609769687de49`; follow-up `584b65e5` виправляє очікувану кількість компонентів без зміни виробничих залежностей.

Інтеграція зберегла 249 прийнятих шляхів #898/#921 і 31 шлях #940: пропусків і відкочувань не виявлено. Незалежна матриця містить 495 production entries: 494 точні донори й один окремо переглянутий складений `desktop_app.py`. У конфлікті OCR-інвентаря залишено справжні поточні `load_runtime_sbom` / `validate_runtime_sbom` і всі старі та нові assertion AST. Це доказ походження й збереження коду; він не означає виконання всіх 495 файлів у цьому прогоні.

З наступного UI взято лише delta `968ab2916da11aa258dbe19e9fdc16cb3a7f9fae` → `70e10a2ac3719b994c6a8a2507c10c30b22d7b5c` та native harness `d196b6ec4be8ebccf511a6913e7a298a8e28b423`. Єдине знайдене source-відхилення — невизначений `tr` у відмові на хибну тему — виправлено в `732a921` через чинний `self._caption`; десять EN/UK регресій вимагають конкретну відмову без save/job. Перехід `732a921` → `27c522` додавав тільки 92 прийняті documentation paths #940; source/tests/harness залишилися незмінними.

Попередні [RES11](RES11_INTEGRATION_20261202_UK.md), [UI #921](RES13_UI_COMPLETION_20261202_UK.md) і [UI/OCR #940](RES10_RES13_INTEGRATION_20261202_UK.md) та [їхній збережений індекс](res10-res13-20261202/evidence-index.json) лишаються на місці й не копіюються вдруге. Їхні результати прив’язані до власних SHA. Пізніший #939 head `a6b9328966ca925d2840ffad3b0dcf5b567a185e` цим документом не оголошено повністю інтегрованим; весь встановлений артефакт #922 також не отримує тут нового ACCEPT.

## Завершені додаткові можливості

| Обсяг | Реалізована й перевірена поведінка |
|---|---|
| Backup UK/EN | Сумісні зміни #794, head `8285dc61e4c682a6ff54d2e7d0063458283bf077`: 55 узгоджених шаблонів, назви й доступні імена; шість чинних service routes; дослівні paths/SHA/dates/counts; збережені два capacity profiles. Negative selection, replacement/root drift, busy/closing і повторний modal-вхід відхиляються до scheduling. |
| Справжній backup roundtrip | 23 native перевірки кожною мовою: repository, два snapshots із chunk reuse й parent token, list/verify/full export/manifest verify, restore до нового кореня, обидві початкові цитати після відновлення. Cancel і stale/modal guards не створюють зайвого результату; cleanup завершує вікна, worker і синтетичні дані. Folder picker використовує явні fixture paths. |
| Контекст джерела | Точні файли #369, head `0906689511de7ba07950d144ae0ebfb5518fe4b3`; чинний мовний helper і незмінний PageSession. Одинадцять шаблонів, дослівний текст/цитата й source authority. 156 native пунктів входять до 542. |
| Desktop/Paged search | 54 додаткові шаблони, локалізовані власні captions/status/counts/topic consent; сумісний `scope_labels` із #494 `8c152a6435c15c74ea05b2fff88c70d38cfcda65`. IDs, query modes, джерела, clipboard, focus та domain payloads збережено. 100 native пунктів входять до 542. |

У 41 повному source-файлі перевірено також обидва історичні managed-OCR модулі, реальний publication worker, 55-компонентний інвентар, spelling, reader dispatch і FFmpeg integrity. Встановлені лише залежності й контрольні runtime; застосунок не встановлювався. Підтверджено повний 55-компонентний lock, code-only Spylls derivative із 21 Python identity, чотири pinned OCR models та FFmpeg 9.1. Тимчасова source-wheel fixture перевіряє ресурси; фінальною поставкою продукту вона не є.

| Справжній wx-сценарій | EN PASS | UK PASS |
|---|---:|---:|
| Стилі цитування | 9 | 9 |
| Переклад | 14 | 14 |
| Налаштування рушія | 31 | 31 |
| Таблиця результатів | 24 | 24 |
| Пошуковий центр | 22 | 22 |
| Голосові профілі | 43 | 43 |
| Контекст сторінки | 78 | 78 |
| Desktop-пошук | 33 | 33 |
| Paged-пошук | 17 | 17 |
| **Разом UI** | **271** | **271** |

Це CPython 3.11.9 і справжній wxPython 4.2.4 MSW. Дані синтетичні, menu events і focus програмні. 46 backup-пунктів обліковуються окремо від UI 542 та pytest 2 244.

## FAIL і NOT_COMPLETED збережено

| Історична перевірка | Фактичний результат і межа |
|---|---|
| Backup locale baseline | 71 PASS / 107 FAIL; після порту три повні модулі — 204 PASS. |
| Page context baseline | 10 PASS / 10 FAIL → 20 PASS. Неправильний cwd окремо завершився exit 2 до виконання тестів — NOT_RUN. |
| Desktop/Paged baseline | 82 PASS / 20 FAIL у 102 випадках; локальний виправлений відбір — 259 PASS. Кількості перекриваються з подальшими прогонами. |
| Invalid-topic composition | 23 PASS / 10 FAIL з конкретним NameError на `8eecee14`; після однорядкового виправлення — 48 PASS у двох файлах. |
| Linux 41-file спроба на `8eecee14` | 15 файлів завершено: 1 563 PASS / 1 FAIL. PDF-preview отримав production resource-admission refusal до важкої роботи при приблизно 764 млн вільних байтів. Контролер зупинено без послаблення лімітів. |
| Решта Linux | 23 раніше незавершені неважкі файли — 587 PASS. Загалом 37 PASS suites, одна FAIL suite і три NOT_COMPLETED: OCR runtime та два E2E. 40 часткових OCR PASS node IDs не прийнято як завершення suite; причина цього OCR-завершення NOT_ESTABLISHED. |
| #922 `002bc631` | Spelling на Windows і Linux: по 11 PASS / 2 FAIL через старе очікування 54 замість фактичних 55. Exact `584b65e5` виправляє очікування; 54 попередні lock/component objects і hashes збережено, додано лише py3langid. |
| #939 `f38ad586` | FFmpeg integrity: 8 PASS / 1 FAIL — Windows lease відмовив deliberate write, стара фікстура чекала POSIX mutation. Новий oracle вимагає same PermissionError + unchanged source на Windows, actual mutation + RuntimeError на POSIX; runtime не послаблено. На `d023` усі 9 PASS. |
| Паралельний #922 `584b65e5` | Збережений snapshot фіксує audio action timeout після десяти хвилин; його не приписано невиконаному FFmpeg case. Desktop на час snapshot ще тривав. Ці окремі програми не приймають весь installed #922 для поточного дерева. |

Хеші вихідних журналів та precise source SHA збережено в [індексі](global-readiness-20261202/evidence-index.json). Оригінальний 89-file packet відновлено без зміни його доказових файлів, зокрема повні журнали baseline FAIL, composition findings і локальні follow-up receipts. Його старі `PENDING` та snapshot-статуси залишені як історичні спостереження; подальші результати мають власні квитанції. Два попередні Windows FAIL #940 та старі installed OCR/Unicode регресії вже є у [раніше опублікованому пакеті](RES10_RES13_INTEGRATION_20261202_UK.md). Новий Windows PASS не переписує історичні FAIL/NOT_COMPLETED.

## Наступний source і відкриті умови

Публічний `09c3196` / tree `ec753d8fdc3c07c581cce963dbfc6e97e6b78149` містить наступні кваліфіковані source-виправлення: SQLite callback identity (141 локальний PASS), ordered reader selection (152), keyboard/launcher guards (467 PASS і один Windows-only NOT_RUN), два COM root edges без зміни 55 компонентів (35), окремі audio hunks та aggregate-CI correction (631). Ці відбори не додаються як унікальна продуктова кількість. Подальший `50031cc2` / tree `42be2a9d0dfed9f7ea5865b18c05369506731f16` додає reviewed Windows-фікстури, POSIX test split і bounded inline-code scanner; його приймання обліковується окремо. Повільний reader-regex варіант не прийнято. Нове bounded-виправлення має власні [146 Windows PASS і точний пакет доказів](res02-bounded-inline-20261202/README_UK.md).

Наступний [узгоджений source-відбір 82 файлів](GLOBAL_FOLLOWUP_20261202_UK.md) і [приватний installed-профіль OCR/бібліотеки](PRIVATE_WINDOWS_DELIVERY_20261202_UK.md) мають окремі завершені квитанції. Повний продукт лишається `IN_PROGRESS`: розширене повне source/installed приймання, фізичне keyboard/NVDA, live Word/Zotero, потрібні реальні моделі та мовна/голосова якість, довгі постановки/пристрої й повний аварійний маршрут мають власні умови. Загальна якість thematic/answer search не змінює статусу від UI PASS: RES11 зафіксував 12/18 retrieved answer-негативів і NOT_DECIDED. Фінальна ліцензійна комплектація, підписання та повний install/repair/uninstall/rollback профіль обліковуються за [acceptance.md](../acceptance.md) і [CLOUD_HANDOFF](../CLOUD_HANDOFF_UK.md).

## Доступність доказів

[GitHub artifact](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46799049061/artifacts/15565683566) та [archive API](https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/actions/artifacts/15565683566/zip) доступні на момент перевірки. API вказує завершення retention **9 грудня 2026, 04:05:23 Europe/Budapest (03:05:23 UTC)**. Постійний пакет містить [точний оригінальний ZIP](global-readiness-20261202/readiness-windows-46799049061.zip), [усі 27 artifact-файлів](global-readiness-20261202/windows/), повний job log, logged qualification payload, exact workflow, первинні review receipts та історичні невдалі спроби. Ці копії не залежать від строку зберігання Actions artifact.
