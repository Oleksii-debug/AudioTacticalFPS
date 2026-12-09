# DONE — узгодження чотирьох аудіотестів із поточними інтерфейсами

Перевірена база кандидата: `87c8fe83350176873314cf56e4623154aa9ae60d`.
Початкові відмови відтворено на `01691ea24ea919b76aff8083a7fa489ac06ec506`.
Зміни стосуються лише чотирьох тестових модулів і цих доказів. Код продукту,
workflow, вхідні дані, перевірки, вибір платформ і часові обмеження збережено.

## Причини та виправлення

| Модуль | Відтворена причина | Виправлення |
| --- | --- | --- |
| `test_clip_crossfade.py` | Два перехоплювачі повертали context manager замість відкритого потоку, який очікує поточний `verified_reader` | Повертати справжній потік і лише запам'ятовувати його. Закриттям володіє код продукту; наявні перевірки фактичного закриття збережено |
| `test_omnivoice_output_signal.py` | Синтетичний manifest не містив поточного поля `runtime` | Додати чинні `runtime` і `device` до fixture; зберегти відмову від старих cache identities |
| `test_res01_copy_enrollment.py` | Допоміжний модуль імпортувався без пакета в режимі `importlib` | Використати `tests.audio.test_openvoice_direct_semantics` |
| `test_res04_output_inventory.py` | Перехоплювач не приймав поточний параметр `cancelled`; ще один допоміжний імпорт був некваліфікованим | Передавати той самий callback до оригіналу та використати `tests.audio.test_res04_completed_output_set` |

Це виправляє саме fixtures. Контроль мутацій, початкових винятків, закриття
потоків, повноти вихідних артефактів, тотожності записів і відсутності публікації
після відмови залишається в повному обсязі.

## Початкові відмови збережено

У живому журналі [Windows job 145350893381](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47421489640/job/145350893381)
зафіксовано 13 падінь crossfade і дві відмови cache/enrollment. Великий Windows
набір на момент підготовки цього запису ще виконувався.

- [Crossfade: 13 FAIL, 43 PASS](original-crossfade.log) і [початковий JUnit](original-crossfade.xml).
- [Два вибрані cache/enrollment тести: 2 FAIL](original-two-fixtures.log).
- [Додаткова локальна перевірка output inventory: 27 FAIL, 24 PASS](original-output-inventory.log).

Останні 27 локальних відмов не видаються за окремо спостережений результат
незавершеного Windows запуску.

## DONE — повна локальна перевірка виправлених модулів

CPython 3.11.18, Linux x86_64, pytest 9.0.2, NumPy 2.3.5. Окреме середовище
має скопійований виконуваний файл Python: справжні синтетичні дочірні процеси,
які fixture запускає за resolved path, використовують ті самі встановлені залежності.

| Режим | Три перші модулі | Output inventory | Failed / skipped |
| --- | ---: | ---: | ---: |
| Source | 162 PASS | 51 PASS | 0 / 0 |
| Ізольований installed | 162 PASS | 51 PASS | 0 / 0 |

Це **213 різних test cases у кожному режимі**, не 426 різних функціональних
перевірок. Кожний installed запуск підтвердив точний збіг усіх 474 задекларованих
Python-файлів встановленого продукту з джерелом.

Після переходу канонічної гілки на `87c8fe` пакет перевстановлено з нового
джерела та всі чотири повні модулі повторно виконано в обох режимах. Жоден
результат PASS з попередньої бази не переносився без цього повторного виконання.

```text
python -B -X utf8 scripts/ci_check.py tests/audio/test_omnivoice_output_signal.py tests/audio/test_res01_copy_enrollment.py tests/audio/test_clip_crossfade.py
python -I -B -X utf8 scripts/ci_check.py --installed tests/audio/test_omnivoice_output_signal.py tests/audio/test_res01_copy_enrollment.py tests/audio/test_clip_crossfade.py
python -B -X utf8 scripts/ci_check.py tests/audio/test_res04_output_inventory.py
python -I -B -X utf8 scripts/ci_check.py --installed tests/audio/test_res04_output_inventory.py
```

Оригінали результатів: [три source-модулі](strict-three-source.log),
[три installed-модулі](strict-three-installed.log),
[source inventory](strict-inventory-source.log),
[installed inventory](strict-inventory-installed.log).
Точні Git blobs тестів, SHA256 доказів і межі перевірки наведено в
[observation.json](observation.json).

## Підготовка середовища та межі

Перші локальні спроби не були PASS: у попередньому середовищі не було NumPy;
resolved дочірній Python також не мав цієї залежності; sparse checkout спочатку
не містив `bootstrap`; нове окреме середовище ще не мало `filelock`. Strict gate
правильно відхилив пропуски та неповне installed джерело. Відмову змінювати
керований базовий Python було збережено; примусового обходу не застосовано.
Після встановлення задекларованих залежностей і повного packaged source виконано
всі остаточні перевірки вище. Подробиці початкових спроб є в JSON.

Новий повний Windows audio gate залишається **PENDING**. Синтетичні дочірні
процеси не підтверджують нейронний inference або акустичну якість; ручний NVDA
також **NOT_RUN**. Окреме виправлення нативного backup driver у
[PR2152](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2152) має власну перевірку.
