# Узгоджене Windows-приймання наступного source — 2 грудня 2026

**DONE для точного відбору source-тестів і автоматичних нативних сценаріїв.** На `55fa284d2e128e41dbbec7fbfc45359e9c4a897d` виконано **82 повні тестові файли: 3 951 різний випадок PASS, 0 FAIL, 0 SKIP**. Окремо успішні **542 різні UI-пункти, 46 різних backup-пунктів і 34 keyboard-спостереження з 30 різними назвами**. П’ять спостережень діалогу налаштувань клавіатури входять до цих 34.

Це власне виконання наступної композиції; попередні 2 244 випадки `d023`, окремі 146 reader-випадків та 336 установлених випадків приватного профілю до 3 951 не додаються. Повний продукт залишається `IN_PROGRESS`.

## Точна прив’язка

| Об’єкт | Ідентичність |
| --- | --- |
| [Source](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/55fa284d2e128e41dbbec7fbfc45359e9c4a897d) | `55fa284d2e128e41dbbec7fbfc45359e9c4a897d` |
| Дерево source | `04697126825110e85624e70deac7c60135726777` |
| [Windows-прогін](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46805971219) / job | `46805971219` / `143203957452`, completed/success |
| Diagnostic commit | `cafb83047bd6da0c56efe79f30125909cc2a0d46` |
| SHA-256 виконаного workflow | `1c26741fabec91fcd9e79aed57851fb68bda40c5786ca131886d53c6eec36ab9` |
| Artifact | `15569920822`, 158 734 байти, 33 ZIP-члени |
| SHA-256 artifact ZIP | `dd730bd03f78b00fc51a711f24f4ec1dfaa320a2beb8340827db913ba77bed36` |

[Фінальна прив’язка](global-followup-20261202/final-binding.json), [точний відбір 82 файлів](global-followup-20261202/test-selection.txt) і [повний підсумок source](global-followup-20261202/final/source-result.json) зберігають фактичні результати. [Незалежний огляд](global-followup-20261202/final-independent-review.json), SHA-256 `595f3c45bb0d50f7845715495e0094bd8d72a2713d49b169a23b3d197cbd6561`, перевірив 32 записи маніфесту, всі 33 ZIP-члени, точні 3 951 node IDs та 368 різних Git-файлів. Checkout був чистим до й після виконання; перевірено всі 55 зафіксованих залежностей.

## Прийнятий обсяг

Відбір об’єднав раніше інтегровані UI, OCR, backup і packaging-контракти з наступними змінами: збереження початкових SQLite callback-помилок, перевірка ordered reader selection, keyboard/launcher admission, поточні COM root edges, нейтральний аудіотаймінг, короткі fixed effects і перетворення частоти, DSP/cache-збіжність та bounded inline-code scanner. Повні provider-тести виконують синтетичний транспорт; реальних платних provider-запитів не було.

Нативні сценарії використовували справжній wxPython 4.2.4 MSW під CPython 3.11.9. UI-кількість охоплює citation, translation, engine, grid, search center, voice, page context, Desktop search і Paged search в EN/UK. Backup виконував справжні repository-операції на синтетичних бібліотеках. Keyboard використовував `wx.UIActionSimulator`, реальний focus і menu events. **34 спостереження не називаються 34 унікальними тестами**: різних назв 30.

Застосунок у цьому workflow не встановлювався. Використовувалися перевірений FFmpeg 9.1, синтетичний PCM, code-only Spylls і закріплений OCR. Модельне чи акустичне приймання нейронних голосів не випливає з цих результатів. [Окремий приватний installed-профіль](PRIVATE_WINDOWS_DELIVERY_20261202_UK.md) має власний source `50031cc2…` і власні квитанції.

## Попередня невдала спроба збережена

[Прогін 46803599425](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46803599425), job `143195941150`, виконав попередній source `50031cc2fa12b8adc9a4583b6d7cfc37ef7c4a91` / tree `42be2a9d0dfed9f7ea5865b18c05369506731f16`.

| Вимір | Фактичний результат |
| --- | --- |
| Source | **3 941 PASS / 10 FAIL / 0 SKIP**; загальний source-gate не прийнято |
| Повністю успішні модулі | 81 файл / 3 938 PASS |
| Єдиний невдалий модуль | `tests/packaging/test_install_bytecode.py`: 3 PASS / 10 FAIL |
| Native UI / backup / keyboard | Успішні 542 / 46 / 34; не перетворюють невдалий source-gate на PASS |

У сирому журналі є 3 942 позначки PASSED. Одна належить unittest-батькові з невдалими subtests; незалежний огляд виключив її, тому прийнятий історичний підсумок — 3 941. [Попередній огляд](global-followup-20261202/failed-50031-independent-review.json), [початкова квитанція](global-followup-20261202/failed-50031/qualification-result.json) й [оригінальний ZIP](global-followup-20261202/readiness-followup-46803599425.zip) залишені без переписування результатів.

Причина — `Path.write_text` у синтетичній фікстурі записував CRLF у Windows. Чинний точний валідатор install.lock правильно відхиляв залишковий CR. [Виправлення](global-followup-20261202/installer-fixture-only.patch) переводить тільки helper на `write_bytes(...encode('ascii'))` з LF. Payload, hash, усі випадки й усі assertions збережено. Попередній статичний огляд не помітив платформне перетворення рядків; цей факт прямо збережено в [незалежному LF-огляді](global-followup-20261202/installer-lf-independent-review.json). Його тодішній `PENDING` є історичним станом; фактичний результат окремого наступного запуску наведено вище.

[Побайтова Git-прив’язка](global-followup-20261202/private-to-source-identity.json) доводить: між `50031` і `55fa` змінився лише цей тестовий файл. Усі інші Git entries, зокрема production, installer, packaging, scripts і workflows, тотожні за mode/type/blob. Приватну встановлену квитанцію не перейменовано на `55fa`: вона залишається квитанцією точного `50031`.

## Докази й межі

Пакет містить обидва повні первинні ZIP із 33 членами кожен, обидва повні job logs у lossless gzip, точні workflows, обидва independent reviews і вибрані JSON-копії для зручного читання. [Опис перетворень](global-followup-20261202/log-derivations.json) відокремлює raw SHA/size, decompressed SHA/size та compressed SHA/size. Фінальний сирий job log має 1 201 174 байти й SHA-256 `750ec4b3fc356729a24237c45dfcc84e177517ea25b70868574c271ac83168ce`. Історичний невдалий — 1 254 636 байтів і SHA-256 `3f0cbf241606f5e2633684183de0bafed644533fe3788ee361576a06b3ddbec9`.

[Індекс](global-followup-20261202/evidence-index.json) охоплює всі прикладені файли, крім самого себе. [Старий 89-file packet і 101-entry індекс](global-readiness-20261202/evidence-index.json) та [початковий reader-пакет](res02-bounded-inline-20261202/README_UK.md) залишаються побайтово незмінними. Пізніший [reader ZIP-аудит](res02-bounded-inline-byte-audit-20261202/README_UK.md) додано окремо.

Ручні NVDA й фізична клавіатура, live Word/Zotero, фізичні медіапристрої, аварійне знеструмлення, повна мовна/голосова якість і підписаний випуск цим прогоном не приймаються. Розширене повне source/installed приймання має власні gates. Під час підготовки цього документа тести, build та install повторно не запускалися.
