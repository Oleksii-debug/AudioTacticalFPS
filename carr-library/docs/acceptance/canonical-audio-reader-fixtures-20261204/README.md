# DONE — сумісність фікстур читання та фінальної перевірки OmniVoice

Перевірена база: `5afc083352119759caf2ea4269f45bf8340c4e01` після інтеграції
[PR2171](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2171).
Змінено два тестові модулі. Код продукту, усі assertions, контрольні
пошкодження, вибір платформ і часові обмеження збережено.

Обмежений огляд тієї частини audio selection, до якої ще не дійшов доступний
живий Windows журнал, знайшов дві відтворювані несумісності. Їхні локальні
результати не видаються за нові Windows результати.

## Причини та виправлення

`test_res12_audio_snapshot_reads.py`: два spies повертали generator context
manager без `fileno` і `close`. Тепер вони повертають обгортку справжнього потоку
на чинних межах `_open_json_file` та `_open_payload_file`. Закриттям володіє
продукт. Застарілий глобальний перехоплювач `Path.open`, потрібний лише попередній
реалізації, прибрано. Точні byte cap та одно-байтовий EOF probe перевіряються
тими самими assertions.

`test_res01_omnivoice_final_admission.py`: синтетичний manifest не містив
чинного поля `runtime`. Додано `omni.digest(omni._ASSETS)`, як у вже наявній
виправленій фікстурі іншої робочої гілки. Неправильна геометрія, мутації runtime,
Stop і позитивні маршрути двома мовами збережено.

## Фактичні результати

| Повний модуль | До виправлення | Source після | Ізольований installed після |
| --- | ---: | ---: | ---: |
| Snapshot reads | 2 FAIL / 16 PASS | 18 PASS | 18 PASS |
| OmniVoice final admission | 13 FAIL / 18 PASS | 31 PASS | 31 PASS |
| Reader close — незмінена суміжна перевірка | 14 PASS | 14 PASS | 14 PASS |

**63 різних cases у кожному режимі**, 0 FAIL, 0 SKIP. Кожний installed запуск
перевірив точний збіг усіх 474 задекларованих Python-файлів. Усі assertion ASTs
двох змінених файлів тотожні початковим.

Початковий запуск відбувся на `87c8fe`; production, bootstrap, runner і всі три
вибрані модулі побайтово тотожні між цією базою та `5afc08`. Остаточні запуски
виконано з окремого checkout `5afc08` із двома виправленнями. Попередні 213 cases
PR2171 тут повторно не виконувались і до числа 63 не додаються.

Середовище: CPython 3.11.18 Linux x86_64, pytest 9.0.2, NumPy 2.3.5,
задекларовані залежності продукту, окремий скопійований Python executable.

```text
python -B -X utf8 scripts/ci_check.py tests/audio/test_res12_audio_snapshot_reads.py tests/audio/test_res12_reader_close.py tests/audio/test_res01_omnivoice_final_admission.py
python -I -B -X utf8 scripts/ci_check.py --installed tests/audio/test_res12_audio_snapshot_reads.py tests/audio/test_res12_reader_close.py tests/audio/test_res01_omnivoice_final_admission.py
```

[Первинний повний журнал](original-source.log), [strict source](strict-source.log),
[strict installed](strict-installed.log), [точні blobs та SHA256](observation.json).

Новий фактичний Windows результат, neural inference, акустична якість і ручний
NVDA для цього кандидата — **NOT_RUN**. Шість POSIX FIFO/symlink cases у модулі
читання та їхній початковий Windows guard збережено без змін.
