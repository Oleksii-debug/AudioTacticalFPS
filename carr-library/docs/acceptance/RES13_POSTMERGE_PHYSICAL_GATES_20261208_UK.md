# RES-13 — приймання після інтеграції та фізичні межі (8 грудня 2026)

## DONE — незалежний звір первинних журналів

Точний виконаний source: `6b6055c97fd264481dad7da93a4cd9fc0729839b` (merge #3165).
Робоча база цього запису: `332bb4e9fc24acaae9b3af429d47d0926632d759`.
Порівняння GitHub: 19 комітів уперед, 28 змінених шляхів; зміни аудіо, ingest, backup, studio UI та упаковки означають, що PASS не переноситься автоматично на нову базу.

- [Windows postmerge #3177, job 147093910969](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47952493360/job/147093910969): 93 різні strict module receipts, 4053 PASS, 0 FAIL/SKIP, усі pytest_exit=0. Вісім нативних груп SUCCESS (keyboard settings, encrypted sync, reader keymap, reader UIA/MSAA, edition EN/UK, EPUB navigation, Save All/deferred close EN/UK, catalog tools). [Артефакт 16120436275](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47952493360/artifacts/16120436275), SHA256 cbc41b7ccd97fcfdc5750a527f7e5228565ed5e0d7c412e064e74d9349a51d7f (метадані GitHub, не локальний повторний хеш).
- [Actual NVDA #3176, job 147093230351](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47952297248/job/147093230351): 10 strict modules / 657 PASS, 0 FAIL/SKIP. Це не додаткові 657 унікальних функцій до 4053. Actual NVDA 2026.3.2 portable/eSpeak, ізольований профіль. 15 перевірок читалки, 20 speech records; 313920 stereo float frames / 48000 Hz, 228 ненульових пакетів із 654, 195756 ненульових семплів, peak 0.37300872802734375, одна discontinuity, 0 timestamp errors. Справжній WASAPI loopback, не фізичне слухання. EN/UK research окремо SUCCESS, по 43 перевірки (також [запис #3186](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3186)); первинний gate звірив обидва звіти, PCM, transcript і providers. [Артефакт 16117594669](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47952297248/artifacts/16117594669). Оригінал не змінено, позицію збережено, власний процес NVDA закрито штатно, тимчасовий звуковий endpoint очищено.
- Попередній Thorium FAIL не скасовується: контрольні видання з тим самим аудіо також не дали звук. Незалежний імпорт, структурна валідність, фактичне відтворення та синхронізація — окремі gates.

Команди фактичних запусків (повний список модулів і параметрів у первинних журналах):
- `python -B scripts/ci_check.py --jobs 2` з 93 явно переліченими модулями у чотирьох пакетах.
- `python -I -B tests/ui/native_reader_keymap_smoke.py --native --source .`
- `python -I -B tests/ui/native_reading_provider_smoke.py --source-commit 6b6055c97fd264481dad7da93a4cd9fc0729839b --report res13-convergence-results/reader-providers.json`
- `python -I -B tests/ui/native_ebook_reader_smoke.py --native --source .`
- `python -I -B -X utf8 scripts/windows_nvda_reader_smoke.py --nvda-receipt nvda-source-results/nvda-runtime.json --source-commit 6b6055c97fd264481dad7da93a4cd9fc0729839b --mode source --require-uninstalled --report nvda-source-results/source/result.json`
- `tests/ui/native_nvda_research_smoke.py` з `--ui-language en` та `uk`, `--speech-output espeak`, exact-source і owned-receipt параметрами з журналу.

## Ручні маршрути — NOT_RUN, не підміняти програмними подіями

Перед початком: окремий тестовий Windows-профіль, окремий каталог даних, тільки синтетичні файли. Зафіксувати SHA source, Windows, NVDA, драйвер Брайля та незалежний читач. Не змінювати робочий профіль NVDA чи його синтезатор. Використовувати вже підготовлене source-середовище; фінальний застосунок не збирати й не встановлювати. Запуск із carr-library: `python -m carr_library --data-dir "D:\\Resonance-acceptance"` (обрати вільний диск/каталог). Для кожного випадку окремо записати фактичну назву, роль, значення, focus, speech, keyboard, PCM, фізичне слухання/Брайль; недоступний пристрій = NOT_RUN.

| ID | Дія без миші | Критерій |
| --- | --- | --- |
| M01 | Alt/F10, стрілки, Enter, Escape: обійти всі наявні меню; File/Файл Alt+F, Library/Бібліотека Alt+L, Options/Параметри Alt+O. | Усі видимі команди доступні, озвучуються назва/стан/shortcut; Escape повертає фокус. |
| M02 | Options → Interface language / Мова інтерфейсу; пройти EN і UK, повторно відкрити програму. | Заголовки, діалоги та статуси відповідною мовою, IDs і shortcuts не змінюються; дослівний текст джерела не перекладається. |
| M03 | Alt+O → Keyboard shortcuts; призначити вільний Ctrl+Shift+F8, створити конфлікт, відхилити reserved Ctrl+C, відновити default. | Точний конфлікт озвучено, невдале призначення не записано, меню й guide показують нове значення. |
| M04 | Відкрити читалку на двосторінковому TXT/EPUB; Ctrl+PageDown, Ctrl+PageUp, Tab, Shift+Tab, Escape, reopen. | Точний уривок, назва й позиція доступні; фокус і resume збережено. |
| M05 | Ctrl+Alt+F, порожній Enter, Tab/Shift+Tab, ввести запит, виконати, вибрати другий результат, Escape. | Чутні помилка, результати та деталі; правильний вибір, фокус повертається до власника. |
| M06 | Ctrl+S/Ctrl+Shift+S із синтетичною зміненою нотаткою, закриття під час збереження, повторне відкриття. | Save не оголошено до durable commit; помилка залишає чернетку, фокус відновлено. |
| M07 | Довгий імпорт/рендер у штатному UI: Tab до стану/Stop, скасувати, повторити, відкрити результат. | Прогрес і завершення/скасування відрізняються; повторна команда не стартує чужий job. |
| M08 | Library → Read EPUB book (Ctrl+Shift+R), зміст/розділи, F3/Shift+F3. | Розділи та знайдений текст оголошено, позиція не підмінюється друкованою сторінкою. |
| M09 | У наявному меню вибрати Read synchronized EPUB or DAISY; відкрити окремо два контрольні видання з 3 главами, Play/Pause/Stop через названі кнопки. | Переходи, реальний звук, синхронність тексту й аудіо, позиція після reopen; оцінки окремо для EPUB і DAISY. |
| M10 | Ті ж два експортовані видання відкрити в незалежному reader із підтримкою відповідного формату; контрольне справне видання з 15+ с аудіо. | Контроль і експорт фактично відтворюються; заміряти PCM та синхронність; не зараховувати лише імпорт. |
| M11 | Export UTF-8 text to Braille / Експортувати текст UTF-8 шрифтом Брайля, окремі EN/UK зразки, потім відкрити результат у читачі з підтримкою формату. | Звірити таблицю, рядки, цифри, пунктуацію й незмінність оригіналу; фізичні комірки та routing keys перевірити на реальному дисплеї. |
| M12 | Повторити основні M01–M11 з фактичним NVDA та фізичною клавіатурою, записуючи PASS/FAIL кожного випадку. | Немає пастки фокуса, мовчазних помилок чи недоступного скасування; синтезатор робочого профілю не змінений. |

Джерела назв та клавіш: `src/carr_library/ui/menu_localization.py`, `ui/command_registry.py` (відносно src/carr_library), `docs/KEYBOARD_SETTINGS.md`, `docs/RUNNING.md`, `tests/ui/native_reader_keymap_smoke.py`. Підказки про меню означають наявні пункти, а не гарантію, що всі пункти прийнято.

**NOT_RUN:** фізична клавіатура, ручна NVDA/слухова оцінка, фізичний Брайль, альтернативний незалежний reader, повний поточний HEAD, final install. На Linux локальна мережа не дозволяє clone (DNS). Докази #3176/#3177 не переносяться на змінений HEAD. RES-13 / напрям 16 залишається OPEN.
