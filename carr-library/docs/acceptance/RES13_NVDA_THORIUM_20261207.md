# RES-13: прийнятий двомовний NVDA та незалежний імпорт, 2026-12-07

**DONE:** автоматизований маршрут справжнього NVDA для читалки й дослідницького центру; незалежний імпорт 6 EPUB/DAISY. **OPEN:** загальне приймання плану 4. Не підміняти фізичне приймання компонентними тестами.

## Windows NVDA

Первинний [FAIL 47780302045/job 146497369483](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47780302045/job/146497369483): обидві локалі досягли 37 перевірок і зупинилися на поверненні фокуса Escape. У `src/carr_library/ui/job_control_state.py` snapshot використовував ефективний `IsEnabled()` під час тимчасового блокування батьківського вікна. Відновлення такого стану залишало notebook та редактор вимкненими. Виправлення зберігає власний `IsThisEnabled()` з резервом `IsEnabled()` для синтетичних контролів. На точному source blob `e259017dcb5a9f64b13d1c64d3b79f997602659d` відтворено 7 FAIL/9 PASS; виправлений blob `65fe1f5449cbf93b4887d22fa1bd9e0edc853c8e` 16 PASS. Додано 16 регресій та два реальні Windows modal-owner сценарії.

Точний кваліфікований кандидат `7e8596d87fa2c78a834031659a378670a8a577c7`, [SUCCESS 47787304363/job 146520592489](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47787304363/job/146520592489), [#2974 MERGED](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2974) як `516c4408f20435b3af20946b1fbcf63b115e9752`. Усі 33 змінені Git blobs кандидата та receiving merge точно збігаються; 11 паралельних змін не перетиналися. Попередні draft PR №2945/2950/2962 закрито як SUPERSEDED, без індивідуального злиття.

- 434 контрактні тести NVDA, нуль FAIL/ERROR/SKIP.
- Десять strict source-модулів: 14+11+17+33+46+29+14+275+20+198 = 657 PASS, нуль FAIL/SKIP. Два реальні modal-owner сценарії PASS.
- Незалежні нативні провайдери: читалка 95 перевірок, research EN 6, UK 6. Справжній NVDA/eSpeak: читалка 15, research EN 43, UK 43, усі PASS. Набори не трактувати як непересічні можливості.
- До Escape обидві локалі зафіксували owner_enabled=false, book_intrinsic=true, book_effective=false, note_intrinsic=true, note_effective=false. Повернення до незбереженого редактора, незмінність джерела, цитати, чернетки й активної бібліотеки PASS.
- Підписаний тестовий аудіодрайвер, ізольована portable NVDA, справжні мовленнєві події, нативний WASAPI loopback, вибіркове очищення власних ресурсів PASS. Політика цифрових підписів не послаблювалася; персональні профілі й приватні матеріали не використовувалися.

[Artifact 16046245061](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47787304363/artifacts/16046245061): незалежно завантажено 8 906 888 байтів, SHA256 `137a9d8ba558b5282228dd72e9e96c96a916b76915a9bb842988f730692efbe0`, 66 записів ZIP, CRC чисті. У трьох result.json статус PASS і точний candidate SHA. Незалежно прочитано RIFF/WAVE format extensible IEEE float32 stereo 48 kHz, усі значення скінченні:

| Маршрут | Тривалість | Ненульові значення |
|---|---:|---:|
| Читалка | 7,91 с | 214594 |
| Research EN | 25,85 с | 2041174 |
| Research UK | 31,44 с | 2552784 |

Сумарно 65,20 с захопленого сигналу; `speaker_or_process_identity=NOT_ESTABLISHED`. Не є незалежною ідентифікацією джерела всіх відліків або фізичним прослуховуванням.

Команди source-кандидата з `carr-library`:

```powershell
python -I -B -X utf8 scripts/ci_check.py --jobs 2 tests/ui/test_reading_desk_accessibility.py tests/ui/test_reading_desk_actions.py tests/ui/test_reader_keymap_context.py tests/ui/test_reader_command_dispatch.py tests/ui/test_federated_labels.py tests/ui/test_federated_search.py tests/ui/test_literal_static_text.py tests/ui/test_res13_native_library_checklist.py tests/ui/test_res13_job_control_state.py tests/ui/test_res13_job_control_lifetime.py
python -I -B -X utf8 -m pytest -vv -s -rs tests/ui/probe_native_job_control_modal.py
```

## Незалежний імпорт

Точний diagnostic-only `a72273282ef8f06d6031604e71c87d79933f801d` від інтегрованого `516c4408f20435b3af20946b1fbcf63b115e9752`; [SUCCESS 47788715096/job 146525315870](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47788715096/job/146525315870). Реальний Thorium Reader 3.5.1 у disposable Linux runner; офіційний пакет amd64 106569576 байтів, SHA256 `72ab951d4963500b68c91a6496c662f30698dc27422a1b1af720b1cfbdfd327e`. Виробничі експортери створили три EPUB і три DAISY 2.02 (WAV, MP3 render, кліп без транскрипції), окремі EPUBCheck та DAISY schema PASS. Усі 6 реальних CLI import повернули exit 0 і точний import success з ізольованим профілем, байти джерела незмінні. Невалідний EPUB відхилено структурним валідатором, не Thorium negative test. Звук видань — синтетичний 440 Hz, не людська начитка.

[Artifact 16046681430](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47788715096/artifacts/16046681430): локально перевірено 75228 байтів, SHA256 `38eca550223615acc0c90931b42a5ab6ac59513d0d76e0655621e89cfb98b08f`, 21 запис, CRC чисті; хеші всіх шести видань незалежно збігаються з manifest.json, thorium-import-report.json 6 PASS.

## Незакриті критерії плану 4

- Новий спільний source-кандидат для RES-02, RES-08, RES-13 зафіксовано на базі `10318ba6748a1cd937d3264e751a14e5c106a391`; CI-only commits `bbbdc754a742dcefaf3c587212516928740328a8` та `9c2f240ef3668851f4127fd9f30fd858d6628d73` не змінюють product source. Run 47790327734 (читалка), 47790327778 (плеєр/конвертер), 47790327760 (NVDA), 47791044753 (усі RES-13 UI-модулі/нативні меню) на момент запису QUEUED; не зараховувати до PASS.
- Thorium GUI playback 47789992250 FAIL на відсутній numpy до відкриття GUI; виправлено без нової залежності у `67dcd7308eca34d1018557167edeca15f4d6403c` і оновлено trigger у `0582403da7496191bb4dce5d4b24e5986968cdf9`. Run 47790843450 ще не прийнятий. GUI playback та точна синхронізація тексту/аудіо не випливають із 6 PASS імпорту.
- Попередній реальний Liblouis x64 4 таблиці / 8 PASS — окремий [доказ](RES13_BRAILLE_PORTABLE_20261207.md), не фізичний дисплей.
- Фізична клавіатура, ручна NVDA перевірка кожної заявленої команди на єдиному кандидатові, фізичні звукові пристрої, незалежне прослуховування, фізичний Брайль, синхронізація тексту/аудіо в незалежному читачі: NOT_RUN, не DONE. Чинний [маршрут RES-13](RES13_NATIVE_ROUTE.md) лишається обов'язковим.
- Фінальне складання та встановлення застосунку NOT_RUN. Не підміняти повне приймання плану частковим PASS.
