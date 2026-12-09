# Незалежне приймання CLI та зведеного native-сценарію

**Фінальне оновлення: actual native 642704 прийнятий на обох мовах.** [Run 48316547261](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48316547261) — SUCCESS. На EN і UK окремо: **449 source PASS, 53 actual native checkpoints, 13 speech assertions**. Усі 47 попередніх checkpoints збережені; 287 завантажених product modules незалежно звірені з точним tested source. Фінальний receipt — `unified-native-642-review.json`, verifier — `verify_unified_native_642.py`.

## CLI: прийнятий вузький обсяг

`../cli-intake-proof/cli-intake-review.json` містить незалежне приймання двох файлів PR #3649. Первинний [run 48310448588](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48310448588) на `6e23bd8fee0dd45dad66ff6fdcea4a8f74ac2f14` має по 427 PASS у 16 повних модулях на Windows і Linux, включно з усіма 10 CLI-випадками. Обидва первинні ZIP збережені, GitHub digest звірено, підсумки повторно обчислено з повних журналів.

Прийнято суворе відкриття наявної бібліотеки, стійкий request ID до виконання worker, відновлення імпорту та всі негативні випадки. Product blob `906d734ccf4fdb97c2b7f59c55a0545bc270d2a4` і test blob `76285a5374021bed1c9cc5783c6198eac90427b8` точно збігаються на tested 6e23, scoped 9a2f і наступному native-виправленні. Перевірено сумісність залежностей із receiver `2c9e5140d5c421027d0516c273dbcfcdcb2580d4`; Windows change-time query та захисні перевірки після розгортання helper збігаються за AST.

Локальний повний CLI-прогін дав 7 PASS / 3 FAIL. Він збережений як **ENVIRONMENT_BLOCKED**, а не перезаписаний успіхом: два subprocess вичерпали незмінні 45 секунд, actual resume отримав відмову shared resource admission; prepared ID уже був виведений. Зафіксована пізніше вільна місткість `/tmp` близько 1.4 GiB була нижчою за незмінну default reservation 2176 MiB. Жодний timeout, profile, policy або assertion не послаблювався. Повторний локальний прогін не запускався.

## Зведений native 44a: фактично пройшли 12 голосових перевірок

[Run 48312762252](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48312762252) на `44a0a79ca7811e705c16e205be4ca19b0fa5dc8e` завершився SUCCESS. Незалежний verifier `verify_unified_native_44.py` прочитав обидва первинні ZIP, а результат зберіг у `unified-native-44a-review.json`.

| Обсяг | EN | UK |
| --- | ---: | ---: |
| Повні source-контракти | 443 | 443 |
| Фактичні native checkpoints | 47 | 47 |
| Підтверджені speech assertions | 12 | 12 |
| Завантажені product modules зі звіреними SHA256 | 287 | 287 |
| Відновлені точні оригінали | 520 | 520 |
| Сторінки джерел | 0 → 1 результат | 0 → 1 результат |

Фактичні receipts підтверджують Enter → Alt+P, нову operation identity кожного завершеного запиту, next enabled → disabled, кінцевий фокус результату, незмінні source/context/copy/draft, власний NVDA/eSpeak/WASAPI endpoint та успішне прибирання. Спільний бюджет пошуку становить 20 секунд, увесь native journey — 180 секунд.

Перенесення 44a → 9a2f має точну межу: всі шість фінальних файлів PR збігаються байт у байт; 286 із 287 завантажених product modules також збігаються. Відмінність `search/thematic.py` відкликає ranking experiment у функціях, які phrase/literal native-маршрут не викликає. Це висновок із вихідного коду, а не твердження про actual run нового commit.

Озвучення назви continuation у 44a/9a **не перевірялося як 13-та assertion**. Усі 62 методи receiver802/donor6e збережені, але це не включало п'ять специфічних Shift+Tab/Space-методів окремого #3631. Тому old proof не закриває пропущену перевірку.

## Мінімальне відновлення 13-ї перевірки

Локальний `2c5f46c90d38a5b4d6debf8a7bac49cca29254c6` і опублікований root у тому самому PR `642704b62a45dd615f5dae51acf5d972de8568a2` мають однакове дерево `4b70aa0e35529fd53842c8ec625bab0b5bf15418`. Чотири змінені файли додають реальний фокус continuation через максимум 24 Shift+Tab і мовлення її видимої MSAA-назви, після чого лишається Alt+P. Усі ці кроки витрачають той самий залишок 20-секундного бюджету; speech додатково обмежене початковими 12 секундами. Fresh tokens, 520 source identity, 180 секунд та старі 12 speech assertions збережені.

Обидва restored workflows — TXT і OCR — вимагають 13 names; окремого нового workflow немає. Повний локальний owned-модуль: **68 PASS**, 48 subtests, 0 FAIL/SKIP, 1.76 секунди; всі 62 старі назви методів присутні. `local-unified-continuation-junit.xml` зберігає первинний результат.

Actual 13 для опублікованого 642704 — **PASS** у штатному native run 48316547261: EN job `148355774008`, UK job `148355774324`. Реальний trace кожної мови: Enter → чотири Shift+Tab → озвучення назви кнопки → Alt+P. Далі нові завершені operation tokens, сторінки [0, 1], кінцевий фокус результату, точні 520 оригіналів, копіювання й evidence, власний NVDA/eSpeak/WASAPI та успішне прибирання. Спільні 20 секунд і journey 180 секунд збережені. Старий 44a proof залишається окремим історичним 12-speech результатом.

Обидва нові ZIP звірені з GitHub digest: EN artifact `16293077503`, SHA256 `a416d19db48990da9b64cb11bd3d3621d38f60fb879fa75d442b55778980cdaf`; UK artifact `16293752880`, SHA256 `7935e39beda542ade8cea922fc0f037dc43a3da9f78435f5f23e26827896c2e0`. Перевірені exact source, transcripts, synth-event identity, WAV hashes і graceful owned NVDA shutdown. Фактичне злиття PR до receiver має підтвердити окреме живе читання.

Це вузьке приймання джерельного CLI та фактичного hosted native research. Збірка/встановлення застосунку, фізична клавіатура, ручна NVDA, фізичне слухання й мовна якість не заявляються. Загальний Plan 6 цим пакетом не позначений DONE.
