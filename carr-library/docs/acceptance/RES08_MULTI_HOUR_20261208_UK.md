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
