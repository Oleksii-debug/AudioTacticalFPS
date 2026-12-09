# DONE — п'ять повних вихідних модулів на Windows і Linux

Фактичні оригінали run **47167548953** підтверджують **270 PASS на Windows** і **270 PASS на Linux**, без помилок, пропусків або ненульового pytest exit. Обидва запускали точний продукт `f53bea7e118cc79288c6f9c834b24ef9b7ea19db` / tree `80182c86ac018523abbc5d6e4da88ef2b1b11843`.

| Повний модуль | Windows | Linux |
| --- | ---: | ---: |
| storage/test_legacy_transcription_recovery.py | 156 | 156 |
| audio/test_owned_audio_processes.py | 27 | 27 |
| audio/test_omnivoice_cpu_runtime.py | 35 | 35 |
| packaging/test_omnivoice_cpu_setup.py | 16 | 16 |
| audio/test_kx47_omnivoice.py | 36 | 36 |

Початковий проблемний тест `test_actual_other_process_canonical_lock_refuses_backup_without_copying` виконався рівно один раз і пройшов на кожній ОС. Виправлення fixture використовує наявний owned-process API, зберігає перевірку відмови під активним блокуванням, відсутність копії та успішний backup після підтвердженого завершення всієї родини процесів. Production guard не послаблено.

## Що сталося із зовнішнім FAIL

Обидва GitHub jobs залишаються **FAIL**. Після успішного завершення всіх п'яти модулів зовнішній обробник очікував рядок `collected N items`, тоді як pytest реально записав `collecting ... collected N items`. Строгі рядки `PASS: ... junit_passed=...`, п'ять RUN і підсумок `5; passed=5; failed=0` уже були правильними.

Один рядок діагностичного контролера тепер допускає лише цей додатковий буквальний префікс. Усі перевірки кількості, порядку модулів, помилок, пропусків, exit status і конкретного початкового тесту залишені. Новий blob — `c65adc71d80e8000c9337af2b9295e40a4ddf7b8`; старий — `9c9408d7d7b64a18d009eeeb388288df9836d721`. Exact Python повторне виконання виправленого контролера — **NOT_RUN**; продукт і моделі не перезапускалися. Окремо перевірено еквівалентні твердження у V8 на оригінальних текстах і відхилення шести навмисно пошкоджених варіантів кожного тексту.

## Оригінальні докази

Read-only run **47170633931**, job **144482710989**, head `eeafca17bb0df97652871e400fc70b2a5f438c6b` завершився SUCCESS. Він перевірив точні metadata/розміри/SHA обох ZIP, прочитав обмежений набір текстів без розпакування чи виконання коду і підтвердив побайтову рівність повних source-before/source-after.

- Windows: artifact **15756129810**, ZIP **587292 B**, SHA256 `1c95534be7a4a292ecf46831f3eb90a5876f855e9e72ad2fad1e2a239f53fb0b`.
- Linux: artifact **15755994834**, ZIP **587123 B**, SHA256 `c778eefd6597b08827af407b0e5cf6943d64ce492e6063a0c10f7335b5781d9b`.
- Кожен повний source snapshot: **3705 файлів**, **907975 B**, SHA256 `766d0000714695c5ca26258ba091e9e1b874af2c3ad26fca261826d96d01c99e`.
- Поруч збережено обидва первинні job logs, повні stdout/stderr тестів, commands.json, незмінені acceptance.json зі статусом FAIL і дані початкового Python origin.
- `source-recovery.json` містить всі точні byte/hash/blob прив'язки та межі результату; `independent-source-review.json` містить незалежну перевірку відновлених оригіналів і вузької зміни парсера.

Windows реально використав CPython **3.11.9** у новому venv: launcher PID **3076**, фізичний interpreter PID **7260**, підтверджене завершення родини. Linux використав CPython **3.11.9**, PID **2670**, також із підтвердженим завершенням. На обох — pytest **9.0.2**, filelock **3.29.0**. Фактичний child із п'ятьма модулями завершився за **70.078 s** / **17.129 s** відповідно.

## Межі прийняття

Це DONE лише для зазначених вихідних модулів та двох конкретних виправлень. Постпарсерні source-origin-after, source-dependency-record і повторне читання dependency wheels не виконалися; їхній PASS не заявляється. Вихідні файли продукту перевірені до/після окремо у finally та підтверджені readback. Тимчасові JUnit XML canonical runner уже прочитав і видалив; їх не відтворювали.

Installed application, desktop profile, GUI/NVDA, моделі, inference, фізичне аудіо та повне прийняття продукту цією перевіркою не покриваються. Їхні окремі фактичні qualification runs зберігають власні результати.
