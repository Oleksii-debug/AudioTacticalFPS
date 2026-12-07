# RES-06 — реальне локальне планування та два незалежні рендери одного плану

Дата: 07.12.2026. **DONE для описаного сценарію**, не повний V3-I і не дозвіл на поширення.

## Точна ідентичність

- Продуктова база: `ef038066793c6658420d0966fdf2124a7c37c198`.
- Виконаний діагностичний HEAD: `e79bb7a9aa71ef9b24e60737b77140741f1a149f`. CI перевірив, що його батько — точна база і що додано лише workflow та мовний каталог, без змін виробничого коду.
- [Windows run 47721385018, job 146309596702](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47721385018/job/146309596702), conclusion SUCCESS. Первинний термінальний маркер REAL_SAME_PLAN_STUDIO_AND_AGENT_PASS о 00:47:23 UTC.
- [Артефакт 16018803492](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47721385018/artifacts/16018803492), 10630 bytes, SHA-256 `2737cfa39f612abe36330f420f24ebf619d982c2f26542f9eadb1ca16058b7e0`. Завантажено окремо, перевірено hash, ZIP CRC чотирьох файлів, внутрішню узгодженість JSON. SHA-256 director-receipt.json `2e33963e6fa41bb9d21c6fd066d284b02c913551c0950463a5f12a137dea2f0d`. Артефакт має обмежений термін зберігання, не містить WAV, ваг або приватних записів.

## Виконані автоматизовані перевірки

Windows Python 3.11.9, pytest 9.2.0. З каталогу carr-library, src у sys.path та pinned FFmpeg у PATH. Вибірка першого виклику pytest.main:

```sh
python -m pytest -q tests/assistant/test_res06_registered_profile_handoff.py tests/assistant/test_res06_selected_script_binding.py tests/assistant/test_res06_local_step_schema.py tests/assistant/test_res06_creative_handoff.py tests/assistant/test_res06_staged_render.py tests/assistant/test_res06_manual_agent_pcm_parity.py tests/assistant/test_res06_local_director_piper.py
```

357 PASS / 113.70 s. Другий фактичний виклик з PYTHONPATH=src:

```sh
python -B -m pytest -q -p no:cacheprovider tests/audio/test_res01_omnivoice_avx2_guard.py tests/audio/test_res01_omnivoice_acceptance_probe.py
```

542 PASS / 17.50 s. 899 PASS, 0 FAIL/SKIP у цих двох неперетинних вибірках одного запуску. Не додавати до них історичні суми.

## Реальний інференс

Qwen2.5-7B-Instruct-GGUF revision `293ca9a10157b0e5fc5cb32af8b636a88bede891`, Q4_K_M (два GGUF shards, хеші у public-weight-hashes.json/model_inputs). llama.cpp b6000, CPU x64, loopback 127.0.0.1:18089, ctx 4096, threads 2, n-gpu-layers 0, temp 0, seed 42, n-predict 512. Один модельний запит, estimate 0 micros. OmniVoiceCPU runtime SHA-256 `2f0feb7261706e53695b8862ab85992586008597077c9e15861dd4be2191c570`. FFmpeg executable SHA-256 `3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf`.

Одна синтетична англомовна референсна репліка, українська репліка OmniVoice та англійська SAPI5, процедурна музика, панорама, пауза 0.25 s. Модельна пропозиція audio.plan не запускає синтез. Непогоджений кліп відхилено, штатний імпорт і повторне відкриття PASS. Окремий затверджений оператором план без зовнішнього кліпу незалежно виконано через AssistantService та StudioController. Спільний render_project, окремі output roots, збережений план не змінено, відмова/скасування до синтезу PASS.

| Вимір | Studio з кліпом | Агент без кліпу | Studio той самий план без кліпу |
|---|---:|---:|---:|
| Частота Hz | 24000 | 24000 | 24000 |
| Кадри | 124684 | 112924 | 112924 |
| Доріжки | 4 | 3 | 3 |
| OmniVoice synthesis s | 434.078 | 430.844 | 431.297 |

Три реальні незалежні синтези (однакові voice, language, text). Контрольні суми однакових погоджених планів: `0edb7e8f2703946fa80e87413aaed681139679bcb903b460a01ecefcca893a8a`. Master SHA-256 **обох** незалежних clip-free рендерів: `adf8e7dbb05f037e7e7bffeb90d25005bb9dbe7b69c43d46c8ba266f91da173b`. Побайтова рівність master спостережена, але не була обов'язковою умовою нейромережевої перевірки. CI перевірив незалежно кожний WAV/PCM, stem identities, timeline, subtitles та відсутність clipping; архів квитанцій не дозволяє заново виміряти сам PCM. Не заявляти, що всі нейронні stems побайтово ідентичні.

## Межі перенесення доказу

Receiver на момент публікації `923073f093d21fbf2efaf0698cc9f37afb9282c0`. Порівняння ef03806 → 3e2628f (34 commits), потім 3e2628f → 923073f (4 commits): чотири основні blobs незмінні:
- assistant/llm.py `9b3dbc1cca2dda3e0f3319e26f5729bd9b9e945e`
- assistant/production.py `4a2f8b8d42f24a0df87cf741654a7762766efc54`
- audio/production.py `c5513cd4db917a31ef83c2db1d0354b4de89bfb3`
- ui/audio_studio.py `683e4ff9fd803c0df60e45d84a59c478d9aae1f3`

Залежність audio/music.py змінилася (`96ed2381f4b42e28b972d97ffc88277eba8f616d` → `a3dedeeee11508a2011ee647f4ce2cd0956c3086`): ACE-Step wav32 transport/float32 admission, а не процедурний сценарій. Пізніші зміни playback_processing.py також не є прямим доказом повторного render acceptance. Новий receiver не виконувався цим CI; результати не переприв'язувати до нього.

## Незакриті gates

- Реальне слухове/семантичне приймання, фізична клавіатура, фактична мова NVDA, індивідуальні дозволені записи: NOT_RUN.
- OmniVoice weights CC-BY-NC-4.0: лише некомерційний діагностичний сценарій; комерційний допуск BLOCKED до окремого дозволу або кваліфікованої альтернативи (первинний public-weight-hashes.json).
- FFmpeg цього CI позначено GPL v3 upstream static build; окрема перевірка умов поширення необхідна. Не ототожнювати його з іншим delivery pack.
- Складніші постановки, повний поточний receiver, фінальна збірка, інсталяція: NOT_RUN. Не змінювати 18 загальних вердиктів на DONE за цим доказом.

Попередній синтетичний доказ побайтової рівності окремий: [#2837](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2837); новий запис лише фіксує факти реального CI.
