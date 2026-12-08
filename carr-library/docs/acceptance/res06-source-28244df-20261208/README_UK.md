# RES-06: післяінтеграційне приймання 2026-12-08

DONE — окремі source/runtime контракти; не фінальний реліз.

- Source Windows/Linux: `28244df8aea348153362360ca904cfc93fbcf83a`.
- Qwen/Piper: `608b6fa8f12d86c8836823fecce8937e520a3d49`, прямий нащадок source (змінено лише 1 файл workflow).
- Linux: 43 модулі, 1059 PASS, 0 FAIL/SKIP. [Первинний журнал](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47992672482/job/147228426191), [архів](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47992672482/artifacts/16138235293), SHA256 `0c0479403e75f1c767243262fde3d0f0801f28ebfdba86bee66431b9623021b9`.
- Windows: 43 модулі, 1049 PASS, 0 FAIL/SKIP. [Первинний журнал](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47992672482/job/147228426602), [архів](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47992672482/artifacts/16136689747), SHA256 `487d11c2643a54f213373b2d5b38e0a3686bb4b0946f4ce9ee56c711722fc5fc`.
- Linux real director: 21 модуль, 1468 PASS, 0 FAIL/SKIP; 10/10 фаз, дві незалежні модельні пропозиції, 5 фактичних синтезів, оцінена вартість 0. [Первинний журнал](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47992699234/job/147228511334), [архів](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47992699234/artifacts/16138600491), SHA256 `24e5fd23b2021d412e01d78eabd28c75413c8738a6b6416259b0c28862647d06`.

Кількості не сумуються: набори частково перекриваються. Windows/Linux включають 38 офлайн модулів, 3 реальні FFmpeg/синтетичні модулі (174 випадки), 1 OS-specific модуль та 20-випадковий реальний локальний HTTP/durable handoff. PCM parity перевіряє source hash, frames/rate/channels/PCM hash, master, subtitles, stems і відсутність повторного синтезу або змін збереженої ручної сцени; голос синтетичний. Реальний Qwen/Piper підтверджує скасування, точний план, відкриття, повторний синтез і незалежне відновлення, не слухову якість.

Команди/точний перелік модулів у [source workflow](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/28244df8aea348153362360ca904cfc93fbcf83a/.github/workflows/res06-composed-source.yml) та [real workflow](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/608b6fa8f12d86c8836823fecce8937e520a3d49/.github/workflows/res06-real-piper-director.yml): `python -B scripts/ci_check.py --jobs 2` з явними модулями, окремі `--allow-loopback` gates, `scripts/qualify_local_director_piper.py` з явним допуском обох маршрутів. Qwen2.5-7B-Instruct Q4_K_M/llama.cpp b6000; CPU 2 threads, context 4096, temp 0, seed 42, n-predict 512; Piper uk_UA-ukrainian_tts-medium. Повні pins у журналі.

# Поточна межа

`f58f545860028883b43ff673cc92c86a881fb42b` містить нові зміни backup/FFmpeg/mastering/translation та інших напрямів; попередні результати не переносити автоматично. #376 superseded, доказ: [коментар](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/376#issuecomment-7508068122). #860: native test body збережено в test_engines.py, але окрема декомпозиція ще не прийнята, тому PR не закрито.

Новий source-only native probe: 4 сценарії programmatic wx command events; справжній assistant dialog, явний preview/run, інвалідація після редагування, реальний AudioStudioActions -> StudioController, незалежне повторне відкриття. Модельна відповідь синтетична, Studio factory спостерігає controller (не відкриває Studio UI). На момент запису NOT_RUN; приймати лише за новим журналом. Нативна фізична клавіатура, справжнє NVDA, слухова якість, commercial clearance і фінальна поставка залишаються NOT_RUN/open.
