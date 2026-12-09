# RES-06: нативна межа голосової пропозиції, 2026-12-08

База: `c00deb33b0ece0645148c576571f0c245820e763`. Попередній draft [#3257](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3257), commit `46a3de00f8a632241225ea97a7ae82d255fa8290`.

Первинний [Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48001835947/job/147258562735): 43 обов'язкові модулі, 1049 PASS, 0 FAIL/SKIP; нативний probe — 3 PASS, 1 FAIL (unknown-voice). [Linux job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48001835947/job/147258562447): 43 модулі, 1059 PASS, 0 FAIL/SKIP; нативний probe не запускався.

Причина: тест помилково вимагав заборонити інертний audio.plan із незареєстрованим голосом. LocalProduction.review_audio_choices(..., render=False) допускає незаповнені ролі в незалежному редагованому проєкті. Реальне audio.produce перевіряє наявність голосу до дозволу на запуск. Це не дозвіл на синтез. Виправлений probe розрізняє ці дві операції та додатково перевіряє відсутній текст джерела. JSON редагується структуровано, а не глобальною заміною після форматування.

Очікування: 6 сценаріїв; approve, decline, invalid-json, missing-source, unknown-voice-draft (перегляд/відмова), unknown-voice-render (відхилення). Новий запуск NOT_RUN до фактичного CI. Виробничий код не змінено; нативне вікно асистента працює з програмними wx-подіями, StudioController відкривається через observer. Фізичне керування, повне вікно студії, NVDA, реальна якість голосу — NOT_RUN. Не підміняти провал першого запуску новими очікуваннями без доказу.
