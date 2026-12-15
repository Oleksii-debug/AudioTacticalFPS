# RES-05: приймання фіксованих ACE-Step залежностей та звірка прав — 8 грудня 2026

Це доповнення до [локальних музичних адаптерів](../LOCAL_MUSIC_ADAPTERS.md) та [плану випуску](../RELEASE_PLAN_UK.md), не нова специфікація. Не є дозволом на постачання. Не змінює виробничий код, маніфест користувача або політику релізу.

## DONE — точний кандидат і реальна модель

[PR 3426](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3426), donor `665d20935fe9c3fd55c70077768c5e58234265a0`, merge `33055c0805f6d1118f15c46b565f2b1a81f30dfb`. [Коментар із квитанцією](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3426#issuecomment-7530012111). Зміни інтегровані побітово: 4/4 Git blobs; 8 інших перевірених RES-05 шляхів збігалися до злиття. Не є повним postmerge rerun усієї платформи.

| Вимір | Linux | Windows |
|---|---:|---:|
| Пакети з точною версією | 57 | 58 |
| Тривалість/частини | 20 с / 2 | 20 с / 2 |
| PCM кадри | 960000 | 960000 |
| LUFS / dBTP | -17.17 / -1.20 | -17.17 / -1.20 |
| Час інференсу та відновлення без негативних проб, с | 695.457086415 | 909.937 |
| Пам'ять, GiB | 13.7905 (child RSS) | 12.7617 (sampled tree RSS) |
| Реальний outpaint, Stop, Resume, PCM assembly | PASS | PASS |
| Похибка складання PCM | 0 | 0 |

Первинні журнали: [Linux job 147740884877](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48140610434/job/147740884877), [Windows job 147740883936](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48140610493/job/147740883936). Підготовчі 8+9+5 unittest methods на кожній ОС PASS; Linux додатково 8 APT tests PASS. Windows окремий незалежний job пропущений за умовою workflow, не зарахований як PASS. Обидві реальні цільові роботи SUCCESS. Linux мережевий namespace; Windows блокування вихідного трафіку конкретних програм, до і після рендеру — BLOCKED, не повна OS isolation.

Незалежна локальна звірка текстових квитанцій: 29 Linux + 30 Windows + 3 cross-receipt checks = 62 PASS, 0 FAIL. SHA-256 ZIP збігаються з GitHub API, CRC усіх записів PASS:
- [Linux artifact 16206437362](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48140610434/artifacts/16206437362), `712358cee37af89cb06eafd1969b6c3fe02d5c71651071b9f6c1a3e9f1791598`.
- [Windows artifact 16208613181](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48140610493/artifacts/16208613181), `f15117d1f84c284a913d388d964ac1bb532dd9395e6f1aa9000b0a56dcc0c9ed`.
- 14 asset hashes та 2 staged code hashes збігаються між цими ОС і попереднім 120-секундним запуском (48080405415).
- Перевірено ланцюг parent SHA256, незмінність префіксу після Stop, відхилення зміни tempo/seed/weights/disk budget, узгодженість RMS/peak/frame/join measurements та межі прав.
- Фінальні WAV SHA256 різні між ОС; однаковий LUFS і seed не означають побітову повторюваність. Текстові докази не замінюють повторного інференсу чи прослуховування.
- Версії пакетів обмежено, але не всі wheel hashes. Повний runtime inventory Linux: 37290 файлів / 7930860267 байтів, Windows: 37304 / 7552632724. Не вважати ці інвентарі ідентичними попереднім; повне походження відмінностей NOT_RUN.
- Команди з журналів: `python -B carr-library/scripts/test_acestep_dependency_lock.py`, `python -B carr-library/scripts/acestep_dependency_lock.py verify linux res05-ace-outpaint-results/dependencies.json` та відповідний Windows verify. Локально повторено ці 5 тестів і обидві перевірки інвентарю на завантажених квитанціях.

## DONE — звірка джерел ліцензій; distribution NOT_RUN

Модель `19671f406d603126926c1b7e2adc169acbcade22`, source `ca1e85fe9430179831e6bc6be790c332190a3866`. Тестовий профіль обмежено трьома компонентами Turbo, VAE, Qwen3-Embedding-0.6B; окремий 5Hz LM не завантажено. Профіль test-only, не розповсюджувати як релізний.

1. Код ACE-Step: [точний LICENSE](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/LICENSE), blob `600451d484a555c1273baa2602f32a37fdd0d0ab`: MIT. Окремі заголовки Apache-2.0 у [Turbo modeling](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/models/turbo/modeling_acestep_v15_turbo.py), blob `013217ac1978b8a44c160df682997dc15f78238c`, і [common config](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/models/common/configuration_acestep_v15.py), blob `e54e1c82f004851d356a0589c8ea94227ed61274`. Зберігати MIT і Apache notices, не замінювати останні загальним MIT ярликом.
2. [Модельна картка ACE-Music](https://huggingface.co/ACE-Music/Ace-Step1.5/blob/main/README.md) показує revision prefix 19671f4, MIT metadata та заяву про комерційне використання створеної музики. [Discussion 27](https://huggingface.co/ACE-Music/Ace-Step1.5/discussions/27) містить відповідь учасника організації Sayoyo про комерційне використання та Qwen2.5 Omni-7B для Captioner/Transcriber; також обіцяно окремий LICENSE. На 08.12.2026 список файлів не показує окремий LICENSE, подальші питання про всі ваги/VAE і походження не отримали відповіді у прочитаній дискусії. Це докази заяв видавця, не незалежний аудит навчальних матеріалів.
3. [Точна upstream документація ALT_VAE.md](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/docs/en/ALT_VAE.md), blob `22771aaef24f01d0e66fe9ec10f2b747abb45c93`, називає bundled Oobleck VAE офіційним та під project license. [Опублікований VAE pointer](https://huggingface.co/ACE-Music/Ace-Step1.5/blob/main/vae/diffusion_pytorch_model.safetensors) SHA256 `da17edb604c40deaf09e9b24974e590d1ca83a374070e5d0884cfa4bed9a99b0` збігається з фактичною квитанцією обох ОС. [Окрема stable-audio-tools-format картка видавця](https://huggingface.co/ACE-Music/ace-step-v1.5-1d-vae-stable-audio-format) називає VAE ACE-Step розробкою під MIT. Не встановлено побітову ідентичність двох форматів, повний training provenance або відсутність чужих обмежених ваг. Точна revision URL не відкрилася через web; не підміняти її main-сторінкою без явної примітки.
4. Qwen3-Embedding-0.6B: [оригінальна картка](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B) Apache-2.0. Вага `0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd` збігається з раніше звіреним pointer у LOCAL_MUSIC_ADAPTERS.md; зберігати окремі умови Qwen.
5. [AudioCraft](https://github.com/facebookresearch/audiocraft) MIT code, [LICENSE_weights](https://github.com/facebookresearch/audiocraft/blob/main/LICENSE_weights) CC-BY-NC-4.0. MusicGen weights не включати до unrestricted commercial profile без окремого дозволу; не робити висновок про всі права на результат лише з ліцензії коду.
6. FluidSynth LGPL-2.1, [TimGM6mb 1.3-5 Debian notice](https://sources.debian.org/copyright/license/timgm6mb-soundfont/1.3-5/) GPL-2 для SF2, GPL-3+ для Debian packaging. Нотис описує походження семплів, не є повною перевіркою кожного семплу або універсальною ліцензією всіх рендерів. Окремі source/notices та output review перед постачанням.
7. Windows CI FFmpeg 9.1 Gyan full build, архів SHA256 `f9a83be8f97b8989a223a15e4af234accd0842bacf7c126af5a3aae759785e48`, native license report GPLv3-or-later. Тестовий runtime не є затвердженим LGPL production package. [FFmpeg legal](https://ffmpeg.org/legal.html): окремо перевірити точну комплектацію й виконання corresponding-source/notice obligations.

## Відкриті гейти

- Distribution clearance: NOT_RUN — відсутнє погоджене повне дерево постачання з notices, source duties, точними wheel hashes, підтвердженням усіх model/sample/output rights.
- Listening, musical continuity, physical keyboard and actual NVDA speech: NOT_RUN — текстові квитанції без WAV та фізичного користувацького середовища; окремий слуховий протокол і реальні результати.
- Multi-hour neural composition: NOT_RUN — 120 с залежних частин прийнято на попередній ревізії, довге MIDI/streaming assembly окремо; не рекламувати як багатогодинну оригінальну нейронну композицію.
- Final app build/install: NOT_RUN за вказівкою власника. Не підвищувати весь RES-05/Plan 3 до DONE на підставі цих субгейтів.
