# Реальна сцена Piper → Studio → MP3

Виконаний сценарій на source `1cf244b32cb4f5bf60a3c1331198b47ccecd885d` має `PASS`: три справжні українські ONNX-голоси, окремий English Flite, явні наголоси, два розділи, DSP, музика, WAV/MP3/SRT/доріжки, вибіркова перегенерація та backup/restore. Початковий MP3 декодовано у 433 910 stereo-кадрів при 24 kHz; після зміни однієї репліки — 428 616. П'ять фактичних викликів синтезу: чотири початкові та один після зміни. Повтор і відновлення не синтезували заново.

**Межі:** під час цього першого restore початкове audio-дерево ще існувало. Перевірка з від'єднаним оригіналом і Windows-повтор — `NOT_RUN`. Це не слухова оцінка, клонування голосу, ручне NVDA чи встановлений фінальний продукт. Окремий Python-script підготовки pinned public runtime ще не виконаний.

`observed-linux.json` містить лише поля, реально прочитані з результату, та попередні setup/verifier FAIL. Повний сирий результат і синтетичне аудіо не вдалося долучити після втрати executor; файл не видається за відновлений raw report. Точний виконаний harness має SHA-256 `c94ebd06e15e2c951df34227541d994ecadf5207a73202ec0cb7eebb97efd913`.

## Windows-повтор

З `carr-library`, із source у `PYTHONPATH`, підготовленими залежностями та pinned FFmpeg/ffprobe:

```powershell
python -B scripts/prepare_piper_studio_runtime.py --destination "$env:RUNNER_TEMP\piper-studio-runtime"
python -B scripts/qualify_piper_studio.py --manifest "$env:RUNNER_TEMP\piper-studio-runtime\manifest.json" --ffmpeg $env:CARR_FFMPEG --output "$env:RUNNER_TEMP\piper-studio-result"
```

Підготовка завантажує лише п'ять фіксованих публічних файлів; кожен має точний розмір і SHA-256. Модель і runtime не додаються до репозиторію або artifacts. Для попередньо отриманих exact assets є `--assets-dir`. Linux-прогін доповнюється `--kernel-offline`; Windows без окремої системної перевірки не заявляє kernel network denial.

## Наступна незалежна перевірка відновлення

Після збереженого Linux PASS harness посилено окремим commit: початкову audio-папку перейменовує перед restore, перевіряє шлях проекту/аудіо всередині restored root, повернуті output/stems усередині restored audio та відсутність повторно створеного original audio. Ця нова версія має `NOT_RUN` до фактичного Windows-повтору; попередній observed receipt стосується лише старого точного harness SHA. Продуктовий код не змінено.
