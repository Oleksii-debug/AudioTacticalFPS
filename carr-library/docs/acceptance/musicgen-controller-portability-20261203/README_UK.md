# MusicGen: прийнято переносимість контролера на рівні source

**DONE — обмежений Linux/source-обсяг.** Точна прийнята ревізія:
[`cbf9769313fdc7f3c8fe6bbccba104ed70aa72cd`](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/cbf9769313fdc7f3c8fe6bbccba104ed70aa72cd),
tree `7b860467b75d38e6c2a79b57833f7fe210327d13`.

Первинний запуск виконав **15 тестів PASS**, без FAIL/SKIP: 8 нових контролера
та 7 наявних вимірювання з реальним FFmpeg. Unittest завершився за **0,875 с**,
повна команда — за **1,026 с**, exit code 0. Моделі не завантажувалися й не
запускалися. Повторного виконання для цього документаційного checkpoint немає.

Запуск зроблено з робочими змінами над `8b3eb5f2f0956b874b7c4cb676f19b0deca99ebf`.
Усі три SHA-256 виконаних source-файлів із первинних JSON точно збігаються
з опублікованим `cbf9769`; окремий незалежний readback це підтверджує.
Поле `parent_source` в оригінальних файлах залишено без змін.

## Первинні докази

- [command.json](command.json) — точний argv, cwd, environment, affinity 2 та ліміт адресного простору 2 ГіБ.
- [result.json](result.json) — source-хеші, час, exit code та хеші журналів.
- [stderr.txt](stderr.txt) — усі 15 імен тестів і первинний підсумок unittest.
- [stdout.txt](stdout.txt) — оригінальний порожній stdout (0 байтів).
- [native-voice-independent-review.json](native-voice-independent-review.json) — незалежна звірка source та чотирьох первинних файлів.

Усі п’ять файлів скопійовано побайтово. SHA-256 незалежного review:
`b348e33d380afca99ae220256d9a4cc8d462222fed5a4f9995a554e19d4c2a2a`.

## Межа приймання

Перевірено Linux-процеси, UTF-8 запит/діагностику, завершення за timeout,
обмеження діагностики, форми interpreter/inventory та вимірювання PCM.
Windows layout/import перевірено fixtures на Linux. **Реальний Windows
інтерпретатор, MSVC/runtime, виконання MusicGen та слухова якість — NOT_RUN
у цьому обсязі.** Наступний окремий крок — підготовка Windows runtime і його
реальна native/inference перевірка. Наявні модельні pins, production worker
та критерії якості цим документаційним checkpoint не змінено.
