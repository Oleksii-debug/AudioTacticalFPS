# RES-02 — повторне приймання після інтеграції SAPI 4 source-binding, 6 грудня 2026

**DONE** для повторного Windows source-прогону інтегрованого коміту, не для всього продукту чи справжнього SAPI 4.

- Точний виконаний коміт: `0b97ceaf6dc911944c5963aada1a303bed7559bf`, [PR №2803](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2803).
- [Run 47697077899, job 146232385288](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47697077899/job/146232385288), completed success. Первинний журнал містить checkout точного SHA, 97 підсумкових JUnit-маркерів, 91 унікальний модуль, 6 повторних виконань. За останнім маркером кожного модуля: **5159 PASS, 0 FAIL, 0 SKIP, 0 ненульових pytest exit**. Повторні модулі не підсумовано.
- [Основний ZIP 16007513448](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47697077899/artifacts/16007513448), SHA-256 за метаданими GitHub: `fecd342d8d010437fc57b7351684d7a5642b0e93eb6caf2b0623c4da96dae341`.
- [Source delta ZIP 16007895799](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47697077899/artifacts/16007895799), SHA-256 за метаданими GitHub: `483b65e090e2f17ade183177e262fde0eb5e9e46280f78a32c35cd8a24c208cf`. У цьому аудиті архіви не завантажувалися; не заявляється незалежна перевірка їхніх байтів.

## Виконані команди й окремі результати

| Команда з журналу | Результат |
|---|---|
| `python -B scripts/ci_check.py --jobs 2 tests/reader/test_live_playback_controls.py tests/ui/test_reader_playback_controls.py` | 11 PASS; уже включені в 5159 |
| `python -B scripts/ci_check.py --jobs 1 tests/e2e/test_reader_local_speech_resume.py` | 1 PASS, Flite, закладка, точний курсор; уже включений у 5159 |
| `python -B scripts/windows_live_reading_smoke.py --native` | 32 нативні перевірки; фактичний SAPI 5 і незалежні FFmpeg-керування |
| `python -B scripts/windows_reader_appearance_smoke.py --native` | 64 нативні перевірки |
| `python -B scripts/windows_speech_preparation_smoke.py --native --output res02-source-results/native-speech-preparation.json` | 48 нативних перевірок |

SAPI 5: Microsoft David Desktop, ID `sapi5:a4a21a4d14ca43b3714c2898`, en-US, 59988 frames / 24000 Hz, PCM SHA-256 `2666d162e40bad74034e0ac209579bfe1866a2095e4ea3e11276502776421f52`. Після FFmpeg — 39992 frames, SHA-256 `c03aed95965b2f3e60d458858ad292c7f02474fd5a7ec4dc341dc561631ac795`. Точні source range, фокус нативного контролу, Stop, очищення та відновлення позиції — PASS. Physical playback, physical keyboard, NVDA — NOT_RUN у цьому виконанні.

## Ідентичність та межі перенесення

[GitHub compare](https://github.com/Oleksii-debug/AudioTacticalFPS/compare/0b97ceaf6dc911944c5963aada1a303bed7559bf...9f27ca334bc12e8b31b19d1d690987aa271ea7ce) показав, що перевірений на початку отримання HEAD `9f27ca334bc12e8b31b19d1d690987aa271ea7ce` є на 14 комітів попереду, без відставання. Сім змінених шляхів: workflow керованих оновлень, матриця RES-15, два скрипти й два тести RES-06 та один тест RES-11. Жодного шляху в `carr-library/src/` не змінено. Це звірка дерева, **не новий Windows-прогін** на цьому HEAD.

Окремі реальні результати, які не слід підміняти старими NOT_RUN:
- [Piper reader](../res02-piper-reader-20261203/README_UK.md): Windows 47138288053, Piper 1.8.0, uk, lada, 5 наскрізних сценаріїв / 3 PCM, ще 6 standalone WAV. Якість на слух та права поставки окремі.
- [LangID](../res02-langid-real-20261206/README_UK.md): Windows 47654485747, 27 перевірок, 6 однозначних уривків. Модуль language_routing.py має той самий Git blob `69f77a827b3c65b0c6b75e2122cf16a2cf52fe5e` на раніше спостереженому HEAD `c4962b8ed0862ba1a826547ab886bd791ca38fa7`. Змішане речення — спостереження, не доведена сегментація всередині речення.
- [OmniVoice reader](../res02-omnivoice-reader-20261206/README_UK.md): Windows 47660470906, один профіль AVX2, en/uk, 7 сценаріїв / 4 PCM-квитанції. Права комерційної поставки НЕ підтверджено.
- [Справжній NVDA, окремий канонічний продукт](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47647881266/job/146077043843): точний installed wheel source `8d01ab3db8bfbec253ab4d293ee15433567a4798`, 15 перевірок reader, офіційний NVDA/eSpeak у свіжому профілі, нативні команди і ненульовий WASAPI loopback. Ручна NVDA, фізична клавіатура, слухова якість NOT_RUN; гілки розійшлися, результат не переноситься автоматично на handoff.

## Незакритий локальний SAPI 4

Інструмент приймання вже інтегровано: `scripts/res02_sapi4_reader_probe.py`. Потрібен конкретний законно встановлений SAPI 4 голос, перевірений machine-local manifest та дозвіл на прямий синтез. Не встановлювати невідомі голоси, не підміняти SAPI 5. У Windows PowerShell, у папці продукту checkout, наявним development Python 3.11+:

```powershell
$env:PYTHONPATH = (Join-Path $PWD 'src')
$sha = (git rev-parse HEAD).Trim()
python -B scripts/res02_sapi4_reader_probe.py --product . --source-commit $sha --manifest 'D:\LOCAL\reviewed-sapi4-manifest.json' --language en-US --output 'D:\LOCAL\res02-sapi4-receipt.json' --accept-direct-use
```

Шляхи D:\LOCAL є прикладами, а не фактичними результатами. Папка для квитанції має існувати поза checkout; файл квитанції має бути новий. Використати точну заявлену мову manifest, не довільний en-US. Не передавати приватні профілі, manifest або NVDA-конфігурацію в GitHub. Цей приклад не виконувався. Реальний SAPI 4, ручна слухова кваліфікація, фізична клавіатура й актуальна NVDA залишаються NOT_RUN. Фінальна компіляція та інсталяція у цьому аудиті не виконувалися.
