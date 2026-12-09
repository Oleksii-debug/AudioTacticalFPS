# RES-08 — багатогодинне приймання конвертера (8 грудня 2026)

Статус: DONE для п'яти source-only сценаріїв і перенесення тестів до handoff. Не фінальне приймання платформи.

- Кваліфікований код: `65782b27b89aff98e3af5f8e7d3a6de4111e2db4`.
- [PR #3444](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3444), merge `d53b69d5dcf5531bc33897ed4fe8848aa168534c`; обидва внесені файли точно відповідають донору.
- [GitHub Actions 48152495079](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48152495079), фактичні журнали Windows 147783039306, Linux 147783039726.
- Windows: 95 distinct modules, 7587 PASS. Linux: 54 distinct modules, 4071 PASS. Нуль FAIL/SKIP у кожному наборі. Повторні когорти не підсумовувати.

Команда з робочої папки carr-library:

```sh
python -B scripts/ci_check.py scripts/qualification/res08/test_multi_hour_conversion.py
```

| Випадок | Windows, с | Linux, с | Результат |
|---|---:|---:|---|
| WAV 1 год | 10.63 | 5.10 | PASS |
| MP3 1 год | 111.40 | 32.83 | PASS |
| FLAC 2 год, Stop/Resume | 15.98 | 9.77 | PASS |
| Opus 2 год | 62.65 | 52.03 | PASS |
| M4A 2 год | 38.87 | 61.52 | PASS |

Фактичні підсумки pytest 5/5 на кожній ОС: 239.78 с Windows, 161.45 с Linux.

Перевірені синтетичний Unicode-шлях, повторне відкриття, геометрія, кадри (для AAC окремий допуск сирого padding до 1023), SHA-256 результату й оригіналу, точні PCM-хеші WAV/FLAC, кінцевий сигнал, скасування після кодування FLAC та повторне виконання, звільнення lease і тимчасових файлів. Матеріал записується порціями; вимірювання RSS і пікового дискового простору не виконано. Початкові незалежні FFmpeg Opus/M4A TIMEOUT збережені в [попередньому звіті](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3444#issuecomment-7530074621); продуктові сценарії в цьому CI пройшли.

Відкриті критерії: фізичне відтворення/слухова оцінка, ручна клавіатура, фактичне озвучення NVDA, пікова пам'ять, повна кваліфікація актуального інтегрованого дерева — NOT_RUN. Новий postmerge CI має власний SHA і не отримує автоматично попередній PASS. #3320 залишається відкритим: цільова гілка запускає owner-install і product-completion автоматично, заборона передчасного складання й інсталяції збережена. Main і канонічна carr-library не змінені.


## 9 грудня — матриця 13 перевірених програмних обсягів RES-08 (не нові CEU)

Точний кваліфікований донор `6ab637826daaa247ee77e81c775b656cb09a6f40`, [run 48185190474](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48185190474). [Windows job 147898242963](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48185190474/job/147898242963): 95 distinct modules, 7598 PASS; [Linux job 147898242533](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48185190474/job/147898242533): 54 distinct modules, 4082 PASS. Нуль FAIL/SKIP. Підрахунок із первинних strict JUnit PASS-рядків; native checks окремо. Результати не додаються до старих прогонів і не переносяться на інший SHA.

**DONE — source qualification only.** 13 функціональних програмних обсягів нижче відповідають ТЗ напряму 8; це не 13 повних напрямів платформи та не твердження про 13 нових реалізацій. Перевірки у рядках можуть перекриватися, їх не підсумовувати.

| № | Завершений програмний обсяг | Фактичний доказ |
|---|---|---|
| 1 | DONE — швидкість, висота, гучність, баланс і підготовка PCM | playback_processing 33 Windows / 34 Linux; native speed mapping, frozen controls, pitch/volume/balance |
| 2 | DONE — глави, маркери, сегменти й межі кадрів | frame_navigation 56/56; worker_frames 160 Windows; native UK/EN матриця 8–192 kHz |
| 3 | DONE — перемотування і повтор A–B | bounded_seek 24/24, repeat_arming 41/41 |
| 4 | DONE — Play/Pause/Resume/Stop/Close та sleep deadline (без фізичного пристрою) | player 37/37, Windows cancel_boundaries 193, native pause/resume та sleep command; затримані команди не підміняють сесію |
| 5 | DONE — плейлист, перевірена заміна запису, збереження та явне відновлення позиції | managed_playback_queue 56 Windows; UI managed queue 20, queue_activation 92/92, playlist_snapshot 35/35; жодного автозапуску збереженої черги |
| 6 | DONE — ідентичність пристрою, буфери, відмова драйвера | playback_devices 46/46, device_buffers 12/12, device_size_receipt 9/9; фізичні пристрої NOT_RUN |
| 7 | DONE — спільні керування студією, плеєром та live/recorded читалкою | Windows live_playback_controls 6, recorded_playback_controls 6, native playback 435 checks; source exact/estimated mapping розрізняються |
| 8 | DONE — локальне кодування/повторне відкриття WAV, MP3, FLAC, Opus, M4A | 49 native checks на кожний формат, actual_ffmpeg PASS |
| 9 | DONE — явний вибір потрібної звукової доріжки відео | 59 native checks із двома аудіодоріжками |
| 10 | DONE — точні канали, частота, тривалість, Unicode й метадані | output_metadata 25 + real 10 per OS; lossless native WAV/FLAC по 51 check; duration_disclosure 24/24 |
| 11 | DONE — відхилення підтверджених пошкоджених контейнерів і меж аудіо | RF64 1230, AIFF/AIFF-C 779, MP3 extent 46, declared extent 81 на кожній ОС; ASF 816 Windows-only у цьому прогоні; Windows додаткові MOV/ADTS/OGG модулі |
| 12 | DONE — цілісність публікації, скасування, відновлення і дискові відмови | media_conversion 133/133, verification_coherence 103/103, export_stop 22/22, queue_process_crash 20/20; kernel ENOSPC Linux 11; backup Windows 20 |
| 13 | DONE — 1–2 години всіх п'яти форматів, обмежені MP3 checkpoints, Stop/Resume довгого FLAC | 5/5 multi-hour на кожній ОС; MP3 46/46 та незалежна 32-frame checkpoint матриця |

| Multi-hour test | Windows, s | Linux, s |
|---|---:|---:|
| 1h WAV | 9.20 | 4.12 |
| 1h MP3 | 15.83 | 12.12 |
| 2h FLAC Stop/Resume | 14.67 | 10.21 |
| 2h Opus | 59.44 | 66.35 |
| 2h M4A | 37.46 | 76.02 |

Попередній [run 48164907688](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48164907688) має реальний Windows 1h MP3 TIMEOUT 180 s; [run 48175002155](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48175002155) відновив multi-hour, але 36 коротких сценаріїв Stop не пройшли. Обидві відмови збережені. Остаточний #3487 зберігає eager checks перших 32 кадрів, bounded subsequent checkpoints і перевірку всіх заголовків. Не збільшено час. [PR #3487](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3487) MERGED `38062b69d1f1566749b4412bf8dbd9844ed3cd2a`; #3479 SUPERSEDED, закрито без злиття. У merge змінено тільки media_worker.py і test_res08_mp3_extent.py. Докази source qualification не є фізичним/NVDA прийманням.

[Оновлений загальнопродуктовий receiver #3320](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3320), SHA `de6c8af4a0d81835a92b853f40d423afebb32160`, [source-only run 48192919671](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48192919671): перенесено MP3, довгі тести і їхній source-only workflow; owner-install/product-completion не змінено. Повторне приймання receiver окреме, merge до його base заборонено до дозволу на фінальну поставку.

Новий exact postmerge candidate для #3464: база `b13d159c378f7ed0c20ab6d93eb969e15419ef10`. Обов'язкова додаткова перевірка штатних закладок (test_reading_state.py, test_res02_bookmark_modal.py, Windows native_reading_desk_smoke.py) — NOT_RUN на момент створення цього запису. Закладки читалки не прирівняні до фізичної аудіонавігації. Повна повторна кваліфікація інтегрованого SHA, вимір product RSS, фактичні NVDA/фізичний звук/клавіатура, встановлена кінцева поставка — окремі відкриті критерії.

Команди:
```sh
python -B scripts/ci_check.py --jobs 2 tests/audio/test_res08_mp3_extent.py tests/audio/test_media_conversion.py
python -B scripts/ci_check.py scripts/qualification/res08/test_multi_hour_conversion.py
python -B scripts/ci_check.py --jobs 2 tests/reader/test_reading_state.py tests/ui/test_res02_bookmark_modal.py
python -B tests/ui/native_reading_desk_smoke.py --native --source .
```

Офіційний контроль v1.1: D08-A DONE (1/3 CEU); D08-B/C BLOCKED, див. control branch state/D08.json. Матриця з 13 програмних обсягів не є 13 CEU. Наступні запуски мають ціль 13 повних CEU з GATES.json, включно з доступними суміжними напрямами після блокування власного. Не повторювати незмінні докази або дробити критерії. Приймання всього RES-08 залишається відкритим до спільного кандидата та невиконаних перевірок.
