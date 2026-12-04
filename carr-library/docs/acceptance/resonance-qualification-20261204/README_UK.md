# Приймання «Резонансу» — 4 грудня 2026

Цей запис зберігає завершені перевірки з точними джерелами та окремо позначає приймання, результати яких ще мають бути остаточно перечитані. Повний продукт залишається **IN_PROGRESS**.

## DONE — інтегроване виправлення аудіоконтейнерів

[PR #2134](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2134) інтегровано у `75b1793be326a39b3ab45b47729acdf3513aec9b`. Усі чотири перевірені production/test/workflow blobs збережено точно; [звірка інтеграції](audio/integration.json).

Фактичний [run 47425528897](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47425528897) завершився **SUCCESS** на джерелі `a3fc6961b2b841526e69f31154e5954aa9e9cbd9`, дерево `e8f059cfcb0d06ac5470beefc1e3a25ebd17d9a0`.

| Перевірка | Фактичний результат |
|---|---|
| Windows source, job 145364913119 | 81 повний модуль, 4749 унікальних PASS, 0 FAIL/SKIP |
| Linux source, job 145364912513 | 35 повних модулів, 1293 унікальних PASS, 0 FAIL/SKIP |
| Нативний Windows-програвач | 369 PASS: справжні controls/focus із синтетичним звуковим пристроєм |
| Нативні конвертації | 8 фактичних PASS-квитанцій: FLAC/WAV/MP3/Opus/M4A, stereo та вибір доріжки відео |

[Повний висновок](audio/summary.json), [модульні результати](audio/qualification.json) та [нативні квитанції](audio/native-receipts-decoded.json) збережено. Числа різних ОС, локальних повторів і нативних перевірок не додаються до одного «унікального» підсумку. Фізичне прослуховування, клавіатура, NVDA та фінальне встановлення цим прогоном не приймалися.

## DONE — цільове приймання поєднаного джерела

На базі `75b1793` без конфліктів поєднано точні перевірені зміни аудіо, читалки та конвертації. Зафіксований HEAD — `1a719d2018bb1dfac517b75b6d08f6f897cdfb78`, дерево — `673fd6ad5c041ace209c8a19919a0ce0307fe522`.

Строгі Linux-перевірки прийняли **16 модулів / 2574 унікальних випадки**: аудіо 981, читалка й підтвердження джерела 1543, конвертація 50. [Точний склад і результати](composed/qualification-summary.json).

**Первісний FAIL збережено:** семимодульний прогін читалки мав 1541 PASS і 2 ресурсні відмови перед запуском імпорту. Повторено тільки два невдалі повні модулі, послідовно: **59 PASS**, без змін джерела, тестів, бюджетів чи лімітів. Щосекундні вимірювання повтору зафіксували мінімум 4 615 086 080 вільних bytes у `/tmp` і 2 590 658 560 у робочій файловій системі. [Первісна квитанція](composed/reader-strict.json) та [окремий повтор із вимірюваннями](composed/reader-serial-retry.json) залишаються різними результатами. Це джерельна перевірка вказаного HEAD, без нового installed/Windows приймання всього поєднання.

## DONE — інтеграція читалки та конвертації

[PR #2144](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2144), head `3949b91`, інтегровано у [6d1c7db](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/6d1c7db0b5a6e22eaec89899c130a6e947f26552). [PR #2156](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2156), head `d569`, інтегровано у [7f7d813](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/7f7d8131d3e5908252a928575a26e7700383f357). **DONE стосується source-інтеграції**; остаточне нативне приймання цих кандидатів ведеться окремо нижче.

## PENDING — остаточні нативні квитанції

| Ділянка | Точний кандидат | Прогін | Стан приймання |
|---|---|---|---|
| Читалка | [PR #2144](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2144), `3949b91d08015090ae03fc2a27a05267c62adf15` | [47429775375](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47429775375) | PENDING; фактичний стан queued |
| Конвертація тексту | [PR #2156](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2156), `d569ac8a6ba47cf03f099399750a0ebdb7981699` | [47428773405](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428773405) | PENDING; фактичний стан queued |
| Чинне виправлення native backup | [PR #2152](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2152), `6d28b76d6dd4f7080465d3335b87e2862bb4a8fb` | [47428553287](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428553287) | PENDING; фактичний стан queued |

Остання звірка чинних backup/owner jobs: **2026-12-04 22:04:04 UTC**. PENDING означає, що остаточне приймання точного кандидата ще не закрито. Source-інтеграція читалки `6d1c7db` і конвертації `7f7d813` залишається DONE; попередні PASS не переносяться на нові нативні кандидати.

## SUPERSEDED — попередній backup-кандидат 3496

Кандидат `3496d959ff86b50207db57e1f463414905244067`, helper blob `c7734c4546aecd5538fc579747e09b9a3fe654f1`, і його [run 47430546506](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47430546506) залишаються окремою історичною діагностикою. Їх замінено для вибору release-виправлення на **#2152 / helper `67f5a0d619985893bcdc64c621d4ba5f8455e2b9`**. Старий кандидат не має перезаписувати чинне виправлення або успадковувати його PASS.

Це дві різні зміни. `c773` відбирає модальні вікна й зберігає життєвий цикл wx; `67f5` усуває саме відправлення стандартної кнопки чужого збереженого вікна через пошук `dialog.FindWindow(id)` та перевірку її власника. Це не твердження, що другий файл містить усі зміни першого. #2152 інтегровано у `3c8ce4807bef971852b9f1d09104df12a35895d2`; фактичне приймання нового source лишається PENDING.

Попередній donor `c773` має source-only Windows 46 перевірок та окремі повторні EN/UK 23/23, без installed приймання. Незалежно перечитаний donor `67f5`, [run 47245563803 / job 144747826442](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47245563803/job/144747826442), має 30 source та ті самі 30 isolated-installed контрактів, 7 installed-native і 23 EN / 23 UK source-native перевірки. Ці результати прив'язані до донорів і не замінюють новий queued-прогін. [Точна квитанція заміни](backup/supersession.json) та [оригінальний source manifest](backup/source-supersession-manifest.json) збережені без зміни bytes; повні журнали повторно не копіюються.

## DONE — вузька source-перевірка канонічного перенесення

На канонічній базі `87c8fe83350176873314cf56e4623154aa9ae60d` підготовлено кандидат `c1d6e1358fcb92e3674e54a58518f6cef8b7c452`, дерево `154e944d9b2a2d10f5e7349b1936d00a2292a366`. Вузький продуктовий delta: шість production-файлів і чотири тести. Строге source-приймання дало **2574 PASS за 72,86 с**; незалежний огляд прийняв цей обмежений склад.

Цей запис внесено за точною квитанцією та ідентичністю, переданими кореневим агентом. На момент підготовки реєстру кандидат **ще не опублікований**; його нове Windows/native/installed приймання не виконане. Це окремий source-результат, не перенесений PASS попередньої композиції `1a719d2` і не вже готовий інсталятор.

## DONE — доступний прийнятий owner-комплект 755161eb

[Фактичний owner run 47428132592](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428132592), job `145373929425`, завершив усі 22 записані кроки SUCCESS на `755161eb6afc7bf866f64df0c67c8abbba9c1988`. Пройшли реальні installed/native/SAPI та NVDA-текст EN/UK gates; перевірка ZIP bytes є окремим пізнішим кроком.

[Resonance-Windows-755161eb6afc.zip](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47428132592/artifacts/15893049842): **676 687 162 bytes**, SHA-256 `69a7d537d0253fa4a1eb93ddb72121f131df557d42bb758734355e4af0385d86`. Термін Actions-зберігання: **2027-01-03 21:48:22 UTC**. Цей комплект зберігає власний source; пізніші канонічні виправлення йому не приписані.

## IN_PROGRESS — новий owner-комплект 87c8fe

Чинна гілка `resonance/owner-cli-dispatch-2133-20261204` уже зареєструвала один новий [owner run 47433882556](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47433882556) на `87c8fe83350176873314cf56e4623154aa9ae60d`; job `145393976710` — **queued**. Це окрема receiving-композиція з canonical Book, перекладом, Help, launcher/SAPI і #2152. Вона не містить ще неопублікований `c1d6e135`.

Новий ZIP і його кінцеве приймання ще не заявлені. Прийнятий `755161eb`, queued `87c8fe` і локальний source-кандидат `c1d6e135` є трьома різними ідентичностями. Повний продукт залишається IN_PROGRESS.

## Збереження доказів

Шість повних журналів збережено лише як детерміновані gzip: `mtime=0`, порожнє ім’я в заголовку, рівень 9. [compression.json](compression.json) містить SHA-256 і розмір як первісних bytes, так і стиснених файлів; розпакування відновлює точний вміст. Аудіожурнали є точним декодованим текстом, повернутим GitHub connector, а не завантаженими ZIP-артефактами. [Походження файлів](provenance.json), [стан приймання](status.json) та [інвентар збережених bytes](manifest.json) додаються окремо.

Два backup JSON збережено як незмінні компактні квитанції. Їхній source manifest описує також зовнішні оригінальні журнали; він не є переліком скопійованих сюди файлів. Точні source/run/SHA-посилання містить provenance.json; чинний manifest.json перелічує тільки фактично збережені тут bytes.
