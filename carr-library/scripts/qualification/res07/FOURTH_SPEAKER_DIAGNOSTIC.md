# Діагностика пропущеного четвертого мовця

## Зафіксоване питання

Чи змінює один наперед визначений комбінований профіль сегментації вихід
**того самого streaming рушія** на двох незмінних половинах AMI EN2002d?
Це діагностика спільного ефекту трьох параметрів, а не незалежна перевірка
якості, підбір оптимальних параметрів чи зміна продуктових налаштувань.

Четвертий референтний мовець FEO072 має репліки 26,750–27,110 та
28,370–28,740 секунди першої половини, разом 730 мс. Його мітка й інтервали
не передаються рушію. Оцінювання після запуску використовує чинний глобальний
оптимальний анонімний mapping, нульовий collar і врахування перекриття.

## Точні початкові значення й попередні результати

У [зафіксованому upstream header](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/src/asr/diar/diar_pipeline.h)
(`70b24bcd254af145a1290c521ffe0b6894e3cf60`) значення `DiarSegmentationCfg`:
onset **0.641**, offset **0.561**, min_duration_on **0.511 с**,
pad_onset 0.229 с, pad_offset 0.079 с, min_duration_off 0.296 с.
[CLI](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8/app/diarize.cpp)
створює цей об'єкт безпосередньо. Preset змінює геометрію streaming, а не ці значення.
CLI має параметри порогів і тривалості, але не експортує frame probabilities.
У цьому запуску upstream не збирається й не змінюється.

Попередній [фактичний first-half результат](../../../docs/acceptance/res07-holdout-20261204/first-half-log-audit.json)
зберігається без перейменування на PASS акустичної якості:

| Режим і змінені аргументи | DER | SHA-256 нормалізованої гіпотези |
| --- | ---: | --- |
| `--preset v3-offline`, default | 0.2803521779425394 | `df8e58d448f9b2fbbee14d6c85b67182611c8e275c9bbbb4839a672e7fa6a945` |
| `--offline`, default | 0.2278962001853568 | `6cc269d4709913e161f7f1b38bfd38751f7634c98045fde6494e3484f5ee8dc7` |
| `--offline --min-duration-on 0.1` | 0.2278962001853568 | `6cc269d4709913e161f7f1b38bfd38751f7634c98045fde6494e3484f5ee8dc7` |

У всіх трьох FEO072 має recall 0, а гіпотеза містить три мітки.
Попередній full-recording DER 23.7315% і перевірена native/product parity
[#2125](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2125) лишаються
окремими спостереженнями. Цей новий запуск не повторює full attention.

## Рівно чотири послідовні спостереження

| Порядок | Незмінний PCM crop | Режим | Профіль |
| ---: | --- | --- | --- |
| 1 | first-half, 0–30 с | `--preset v3-offline` | default, без segmentation overrides |
| 2 | first-half, 0–30 с | `--preset v3-offline` | `--onset 0.5 --offset 0.5 --min-duration-on 0.1` |
| 3 | baseline, 30–60 с | `--preset v3-offline` | default, без segmentation overrides |
| 4 | baseline, 30–60 с | `--preset v3-offline` | `--onset 0.5 --offset 0.5 --min-duration-on 0.1` |

Обидві половини вже переглянуті й походять з одного запису; це не незалежний
holdout. Пороги та порядок фіксуються до нового виконання. Новий профіль
відрізняється від усіх трьох попередніх first-half команд. Інші аргументи,
модель, frontend, потоки, PCM samples, reference і DER залишаються однаковими
в кожній парі. Рушій отримує CPU, явний локальний GGUF, `--no-batching` і RTTM.

Збережені публічні pins:

- Runtime: NeMo-Speech.cpp v0.3.1, commit `abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8`;
  ZIP SHA-256 `18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8`.
- Model: `nvidia/Nemotron-3-Diarization@f667ed73aee57d40cc39428eb768b4fd87a0a29e`,
  Q8_0, 107,012,128 bytes, SHA-256 `08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1`.
- Original WAV Git blob `40397e464c4f51d8c71f8859d056ad99fb1ba6ff`;
  RTTM `2c6230367a667712aa90e911b392d197d02872f0`.

## Один runner і чинні межі

Після review точний push у гілку `res07/fourth-speaker-diagnostic-20261204`
запускає чинний `res07-native-diarization.yml` і обирає **один** matrix entry.
Новий push trigger містить тільки цю точну назву, без wildcard; чинний product
push лишається. Для діагностичних PR/dispatch зберігається попередній selector
`res07/fourth-speaker-diagnostic-*`. Звичайні PR та інші qualification branches
зберігають попередні matrix entries. Для цього запуску PR не потрібен.

`fourth_speaker_diagnostic.py prepare` викликає чинну публічну підготовку один
раз і створює чотири незалежні, повторно перевірені копії pack. Кожен case має
свій manifest, native output, observation, score і report. Нові root/leaf
директорії та no-replace publication зберігаються. Виконуваний файл кожної копії
отримує власне чинне ім'я правила `RES07-Native-<32 hex>`; перевірка фактичної
ізоляції й видалення лише створених правил лишаються обов'язковими діями runner.

`qualify` послідовно викликає існуючий native runner рівно чотири рази. Його
**300 с**, **64 KiB** diagnostic streams, **1 MiB** staging output і **2 threads**
не змінені; job лишається **20 хвилин**. Чотири повні 300-секундні timeouts
вичерпали б зовнішній час ще без preparation: outer deadline має пріоритет,
це не гарантія завершення всіх cases у деградованому середовищі. Попередні
30-секундні streaming спостереження виконували inference приблизно за 1.7 с;
це орієнтир здійсненності, не бюджет нового запуску.

Один seed і чотири копії потребують приблизно 0.6 GB робочого диска CI.
Великих завантажень або моделей у локальному workspace для підготовки цього
кандидата не потрібно. GGUF, binaries і caches не потрапляють в artifact.

## Збереження й трактування результатів

`comparison-plan.json` містить exact source, defaults, intervention, фіксований
порядок та hashes чотирьох manifests. Кожен case зберігає незмінний публічний
PCM/reference, raw RTTM, спостереження, усі DER components, per-speaker/stratum
diagnostics, нативний stderr і первинний report. `comparison.json` також показує
число інтервалів та впорядкований список їхніх тривалостей.

Звичайна помилка одного case не скасовує інші фіксовані спостереження. Вона
залишається FAIL. Interrupt не запускає решту: їхній статус NOT_RUN зберігається.
Artifact upload має `if: always()`. Неповне виконання не стає PASS.

Execution PASS означає лише прийняті фактичні виходи всіх чотирьох викликів.
`quality_gate=NOT_DEFINED`, `acceptance=NOT_CERTIFIED` зберігаються. Окремо
порівнюються FEO072 recall, загальна кількість міток, miss/false alarm/confusion,
показники решти мовців і false alarms на другій половині. Чотири мітки самі по
собі не підтверджують правильне розрізнення чотирьох мовців. Не можна вивести
маргінальний ефект окремого порога, калібрування posterior або загальну якість
з однієї такої комбінованої зміни. Продуктові defaults тут не змінюються.
